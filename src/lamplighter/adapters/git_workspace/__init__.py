"""Copies of your repositories made with git, and the stage repository of each."""

from lamplighter.adapters.git_workspace.git_version import git_problem
from lamplighter.adapters.git_workspace.workspace import GitRepo, GitWorkspace

__all__ = ["GitRepo", "GitWorkspace", "git_problem"]
