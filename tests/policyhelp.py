"""Set up policy state for a test, skipping the signature on purpose."""

from claude_computer_use.security import changes, policy


def edit(op, name=None, **fields):
    pol = policy.load_policy()
    changes.apply(pol, {"op": op, **({"name": name} if name else {}), **fields})
    policy.validate(pol)
    policy.save_policy(pol)


def add_client(name, **fields):
    token = policy.new_token()
    edit("client_add", name, token_sha256=policy.hash_token(token), **fields)
    return token
