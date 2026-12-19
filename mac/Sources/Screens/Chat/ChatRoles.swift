// The roles only the chat's screens set their text in: the chat's head, its
// messages and replies, its lines, and its side panels.

import Design
import SwiftUI

extension TextRole {
    /// A fact on a run's line that warns, such as that the reply and the
    /// record differ: amber, so it does not read as a link beside "Details".
    static let chatWarning = TextRole(
        .ui(.size13Half, .medium, line: .line22), Palette.amberInk, night: Palette.amber,
        oneLine: true)
    /// A chat's name, in its page's head.
    static let chatTitle = TextRole(
        .ui(.size14Half, .medium, line: .line22), Palette.ink, oneLine: true)
    /// A message the owner wrote, in its bubble in a chat.
    static let chatMessage = TextRole(.ui(.size15Half, line: .line25), Palette.ink)
    /// Lamplighter's reply in a chat.
    static let chatReply = TextRole(.ui(.size15Half, line: .line26), Palette.ink)
    /// The headings of a reply, of sizes 1, 2 and 3.
    static let chatReplyHeadings = [
        TextRole(.ui(.size18, .semibold, line: .line28), Palette.ink, heading: true),
        TextRole(.ui(.size16Half, .semibold, line: .line26), Palette.ink, heading: true),
        TextRole(.ui(.size15Half, .semibold, line: .line26), Palette.ink, heading: true),
    ]
    /// Lines a reply quotes.
    static let chatReplyQuote = TextRole(.ui(.size15Half, line: .line26), Palette.ink2)
    /// A step a run at work has finished, in the chat's list as it works.
    static let chatStepDone = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// A quiet mark over a reply, such as that it may be a repeat.
    static let chatReplyMark = TextRole(
        .ui(.size12Half, .medium, line: .line18), Palette.ink3)
    /// A line across a chat in the service's words, such as where a run
    /// carried on.
    static let chatLine = TextRole(.ui(.size13, line: .line20), Palette.ink3)
    /// The step a run is at now, in that list.
    static let chatStepNow = TextRole(.ui(.size14Half, .medium, line: .line22), Palette.ink)
    /// The sentence that explains a part of a chat's details.
    static let chatDetailText = TextRole(.ui(.size14, line: .line22), Palette.ink2)
    /// What one step did, at the head of its panel.
    static let chatStepTitle = TextRole(
        .ui(.size15, .medium, line: .line23), Palette.ink, heading: true)
    /// When a step ran, and a quiet note in its panel.
    static let chatQuiet = TextRole(.ui(.size13Half, line: .line21), Palette.ink3)
    /// A saved line in a code box: a call, an argument, a result.
    static let chatCode = TextRole(.mono(.size13, line: .line20), Palette.ink)
    /// The tool's name at the top of a saved call.
    static let chatCodeTool = TextRole(.mono(.size13, .medium, line: .line20), Palette.ink)
    /// An argument's name beside its value, quieter.
    static let chatCodeName = TextRole(.mono(.size13, line: .line20), Palette.ink3)
    /// The title of a part that opens only when asked.
    static let chatClosedTitle = TextRole(
        .ui(.size13Half, .medium, line: .line21), Palette.ink, oneLine: true)
    /// The quiet words beside it, on what the part is.
    static let chatClosedNote = TextRole(.ui(.size13, line: .line20), Palette.ink3)
}

extension ReplyRoles {
    /// A reply in a chat.
    static let chatReply = ReplyRoles(
        body: .chatReply, headings: TextRole.chatReplyHeadings, code: .chatCode,
        quote: .chatReplyQuote)
}
