"""Finds the tab a comment is in, so its helper works on that tab alone."""

from dataclasses import dataclass, replace

from lamplighter.core.artifact_tabs import tab_holding, tab_view, tabs_of
from lamplighter.ports import ArtifactAt, ArtifactComment, ArtifactLibrary, Failure


@dataclass(frozen=True, slots=True)
class CommentedTab:
    """What a comment's helper works on: a tab, or an artifact without any.

    `at` has no tabs. `comment` is on no one part when you wrote it on the tab.
    """

    at: ArtifactAt
    comment: ArtifactComment


async def commented_tab(
    comment: ArtifactComment, at: ArtifactAt, library: ArtifactLibrary
) -> CommentedTab | Failure:
    """Give the tab the comment is in, as it is in this version."""
    tabs = tabs_of(at)
    if not tabs:
        return CommentedTab(at, comment)
    tab = tab_holding(at, comment.part_id)
    if tab is None and comment.part_id is not None:
        # The part may have gone while what the comment made of it is still there.
        then = await library.get_at(comment.artifact_id, comment.at_version)
        if isinstance(then, Failure):
            return then
        was = None if then is None else tab_holding(then, comment.part_id)
        tab = next((each for each in tabs if was and each.part_id == was.part_id), None)
    # One on everything was written when there was one tab: with more, the app
    # puts the tab's id in it.
    tab = tab or tabs[0]
    on_tab = comment.part_id == tab.part_id
    own = replace(comment, part_id=None) if on_tab else comment
    return CommentedTab(tab_view(at, tab), own)
