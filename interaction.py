"""Defer foreground-only interactions, never background work."""


def defer(parent, callback):
    if parent is None:
        return False
    shell = parent.window()
    if not hasattr(shell, "inbox"):
        return False
    if shell.closing:
        return True
    for i, w in shell.spaces.items():
        if parent is w and shell.index != i:
            shell.inbox[i].append(callback)
            shell.update_activity()
            return True
    return False
