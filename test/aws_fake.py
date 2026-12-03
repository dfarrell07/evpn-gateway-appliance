"""Shared AWS CLI, state and environment for the Direct Connect and VPN tests."""

import json
import os
import sys


class APIError(Exception):
    def __init__(self, code, message="TEST injected"):
        super().__init__(code)
        self.message = message


def request(tmp, call, handler):
    """CLI and Query requests are sequential within a case; keep state even on error."""
    state = os.path.join(tmp, "state.json")
    with open(state) as f:
        st = json.load(f)
    try:
        return handler(st, call)
    except APIError as e:
        call["error"] = str(e)
        raise
    except Exception:
        call["error"] = "invalid fake request"
        raise
    finally:
        with open(state, "w") as f:
            json.dump(st, f)
        with open(os.path.join(tmp, "calls.log"), "a") as f:
            f.write(json.dumps(call) + "\n")


def fake_aws(argv, handler):
    import jmespath

    opts = {}
    for arg in argv[2:]:
        if arg.startswith("--"):
            name = arg[2:]
            opts[name] = []
        else:
            opts[name].append(arg)
    call = {"source": "cli", "argv": argv}
    try:
        out = request(os.environ["AWS_FAKE_DIR"], call, lambda st, c: handler(st, c, opts))
    except APIError as e:
        action = "".join(w.title() for w in argv[1].split("-"))
        print(f"An error occurred ({e}) when calling the {action} operation: {e.message}", file=sys.stderr)
        return 254
    out = jmespath.search(opts["query"][0], out) if "query" in opts else out
    if opts.get("output") == ["text"]:
        print("\t".join(map(str, out)) if isinstance(out, list) else out)
    else:
        print(json.dumps(out))
    return 0


def isolated_env(tmp):
    config = os.path.join(tmp, "ansible.cfg")
    with open(config, "w") as f:
        f.write("[defaults]\n")
    # Dead endpoints fence modules that run past the CLI; VPN tests supply their loopback server instead.
    return dict({k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "ANSIBLE_"))},
                PATH=tmp + os.pathsep + os.environ["PATH"], AWS_FAKE_DIR=tmp,
                ANSIBLE_HOME=os.path.join(tmp, "home"), ANSIBLE_CONFIG=config,
                ANSIBLE_INVENTORY=os.devnull, ANSIBLE_NOCOLOR="1",
                ANSIBLE_LOCALHOST_WARNING="false", ANSIBLE_INVENTORY_UNPARSED_WARNING="false",
                ANSIBLE_COLLECTIONS_PATH=os.pathsep.join([
                    os.path.expanduser("~/.ansible/collections"), "/usr/share/ansible/collections",
                    os.environ.get("ANSIBLE_COLLECTIONS_PATH", "")]),
                AWS_URL="http://127.0.0.1:9", AWS_ENDPOINT_URL="http://127.0.0.1:9",
                AWS_DEFAULT_REGION="us-west-2", AWS_REGION="us-west-2",
                AWS_ACCESS_KEY_ID="testing", AWS_SECRET_ACCESS_KEY="testing", AWS_EC2_METADATA_DISABLED="true",
                AWS_CONFIG_FILE=os.devnull, AWS_SHARED_CREDENTIALS_FILE=os.devnull,
                NO_PROXY="127.0.0.1", no_proxy="127.0.0.1")
