// The roles only the chat's screens set their text in: the chat's head, its
// messages and replies, its lines, and its side panels.

import Design
import SwiftUI

extension TextRole {
    /// A fact on a run's line that warns, such as that the reply and the
    /// record differ: amber, so it does not read as a link beside "Details".
    static let chatWarning = TextRole(
        .body, Palette.amberInk, night: Palette.amber,
        oneLine: true)
    /// A chat's name, in its page's head.
    static let chatTitle = TextRole(.body.semibold, Palette.ink, oneLine: true)
    /// A message the owner wrote, in its bubble in a chat.
    static let chatMessage = TextRole(.reading, Palette.ink)
    /// Lamplighter's reply in a chat.
    static let chatReply = TextRole(.reading, Palette.ink)
    /// The headings of a reply, of sizes 1, 2 and 3.
    static let chatReplyHeadings = [
        TextRole(.title, Palette.ink, heading: true),
        TextRole(.heading, Palette.ink, heading: true),
        TextRole(.reading.semibold, Palette.ink, heading: true),
    ]
    /// Lines a reply quotes.
    static let chatReplyQuote = TextRole(.reading, Palette.ink2)
    /// A step a run at work has finished, in the chat's list as it works.
    static let chatStepDone = TextRole(.body, Palette.ink3)
    /// A quiet mark over a reply, such as that it may be a repeat.
    static let chatReplyMark = TextRole(.small, Palette.ink3)
    /// A line across a chat in the service's words, such as where a run
    /// carried on.
    static let chatLine = TextRole(.small, Palette.ink3)
    /// The step a run is at now, in that list.
    static let chatStepNow = TextRole(.body.semibold, Palette.ink)
    /// The sentence that explains a part of a chat's details.
    static let chatDetailText = TextRole(.body, Palette.ink2)
    /// What one step did, at the head of its panel.
    static let chatStepTitle = TextRole(.heading, Palette.ink, heading: true)
    /// When a step ran, and a quiet note in its panel.
    static let chatQuiet = TextRole(.small, Palette.ink3)
    /// A saved line in a code box: a call, an argument, a result.
    static let chatCode = TextRole(.code, Palette.ink)
    /// The tool's name at the top of a saved call.
    static let chatCodeTool = TextRole(.code.semibold, Palette.ink)
    /// An argument's name beside its value, quieter.
    static let chatCodeName = TextRole(.code, Palette.ink3)
    /// The title of a part that opens only when asked.
    static let chatClosedTitle = TextRole(.body.semibold, Palette.ink, oneLine: true)
    /// The quiet words beside it, on what the part is.
    static let chatClosedNote = TextRole(.small, Palette.ink3)
}

extension ReplyRoles {
    /// A reply in a chat.
    static let chatReply = ReplyRoles(
        body: .chatReply, headings: TextRole.chatReplyHeadings, code: .chatCode,
        quote: .chatReplyQuote)

    /// A text Lamplighter wrote on another page, such as a job's reply: set
    /// as a chat's reply is, around the page's own role for its body.
    static func written(body: TextRole) -> ReplyRoles {
        ReplyRoles(
            body: body, headings: TextRole.chatReplyHeadings, code: .chatCode,
            quote: .chatReplyQuote)
    }
}
