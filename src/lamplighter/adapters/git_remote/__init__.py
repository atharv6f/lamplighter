"""The repository remote that runs git against your GitHub remotes."""

from lamplighter.adapters.git_remote.remote import GitRemote, script_helper

__all__ = ["GitRemote", "script_helper"]
