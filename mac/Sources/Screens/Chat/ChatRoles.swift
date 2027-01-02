// The roles only the chat's screens set their text in: the chat's head, its
// messages and replies, its lines, and its side panels.

import Design
import SwiftUI

extension TextRole {
    /// A chat's name, in its page's head.
    static let chatTitle = TextRole(.body.semibold, Palette.ink)
    /// A message the owner wrote, in its bubble in a chat.
    static let chatMessage = TextRole(.reading, Palette.ink)
    /// Lamplighter's reply in a chat.
    static let chatReply = TextRole(.answer, Palette.ink)
    /// The headings of a reply, of sizes 1, 2 and 3.
    static let chatReplyHeadings = [
        TextRole(.title, Palette.ink, heading: true),
        TextRole(.answer.semibold, Palette.ink, heading: true),
        TextRole(.answer.semibold, Palette.ink, heading: true),
    ]
    /// Lines a reply quotes.
    static let chatReplyQuote = TextRole(.answer, Palette.ink2)
    /// What a step did, in the chat's lines of a run's work.
    static let chatStep = TextRole(.body, Palette.ink3)
    /// What the step touched and how it went, after it; and the time a run
    /// has worked.
    static let chatStepAside = TextRole(.body, Palette.ink3)
    /// What the owner should know of the steps without opening them.
    static let chatStepNote = TextRole(.body, Palette.ink2)
    /// A quiet mark over a reply, such as that it may be a repeat.
    static let chatReplyMark = TextRole(.small, Palette.ink3)
    /// A line across a chat in the service's words, such as where a run
    /// carried on.
    static let chatLine = TextRole(.small, Palette.ink3)
    /// What can be done with a message or an answer, in the line under it.
    static let chatPress = TextRole(.body, Palette.ink3, oneLine: true)
    /// What an answer changed, on its card.
    static let chatCardTitle = TextRole(.body, Palette.ink)
    /// A link in a quiet line of the chat, the same size as the words beside
    /// it.
    static let chatRunLink = TextRole(.small, Palette.ink2, oneLine: true)
    /// The step a run is at now, in those lines.
    static let chatStepNow = TextRole(.body, Palette.ink)
    /// The press that opens the run in Phoenix.
    static let openTrace = TextRole(.body.semibold, Palette.teal, oneLine: true)
    /// The message an answer is to, over the answer's details.
    static let detailMessage = TextRole(.body.semibold, Palette.ink)
    /// The title of a card that counts, its dates, and a number at the end of
    /// one of its rows.
    static let useCardTitle = TextRole(.body.semibold, Palette.ink, oneLine: true, heading: true)
    static let useCardDays = TextRole(.small, Palette.ink3, oneLine: true)
    static let useCardAmount = TextRole(.body, Palette.ink, oneLine: true)
    /// A number at the end of a line of the details.
    static let detailCount = TextRole(.body, Palette.ink, oneLine: true)
    /// The sentence that explains a part of a chat's details.
    static let chatDetailText = TextRole(.body, Palette.ink2)
    /// What one step did, at the head of its panel.
    static let chatStepTitle = TextRole(.heading, Palette.ink, heading: true)
    /// The title of an artifact, over its page and on its card. Where there is
    /// too little room for it, it is cut: a title as wide as its words would
    /// push the window past the edge of the screen.
    static let artifactTitle = TextRole(.body.semibold, Palette.ink, heading: true)
    /// What an artifact is, beside its title on its card.
    static let artifactType = TextRole(.small, Palette.ink3, oneLine: true)
    /// When a step ran, and a quiet note in its panel.
    static let chatQuiet = TextRole(.small, Palette.ink3)
    /// What a web page says, in an opened step.
    static let chatPageWords = TextRole(.body, Palette.ink)
    /// A saved line in a code box: a call, an argument, a result.
    static let chatCode = TextRole(.code, Palette.ink)
    /// The tool's name at the top of a saved call.
    static let chatCodeTool = TextRole(.code.semibold, Palette.ink)
    /// An argument's name beside its value, quieter.
    static let chatCodeName = TextRole(.code, Palette.ink3)
    /// The title of a part that opens only when asked.
    static let chatClosedTitle = TextRole(.body.semibold, Palette.ink, oneLine: true)
}

extension ReplyRoles {
    /// A reply in a chat.
    static let chatReply = ReplyRoles(
        body: .chatReply, headings: TextRole.chatReplyHeadings, code: .chatCode,
        quote: .chatReplyQuote)
    /// What the model wrote before a step, among the steps.
    static let chatStepSaid = ReplyRoles(
        body: .chatStep,
        headings: Array(repeating: TextRole.chatStepNow, count: TextRole.chatReplyHeadings.count),
        code: .chatCode, quote: .chatStep)
    /// What the model thinks, of which only the last lines are in view while
    /// it goes on.
    static let chatThinking = ReplyRoles(
        body: chatStepSaid.body, headings: chatStepSaid.headings, code: chatStepSaid.code,
        quote: chatStepSaid.quote, onWholeLines: true)

    /// A text Lamplighter wrote on another page, such as a job's reply: set
    /// as a chat's reply is, around the page's own role for its body.
    static func written(body: TextRole) -> ReplyRoles {
        ReplyRoles(
            body: body, headings: TextRole.chatReplyHeadings, code: .chatCode,
            quote: .chatReplyQuote)
    }
}
