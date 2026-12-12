// The canvas's ways of setting a line of text: each is a text style, a colour,
// and whether the line may wrap. A block sets its words in one of these, and a
// screen sets a view it hands in, such as a record's text, in one of these
// too, so the same part of a page looks the same wherever it is.

import SwiftUI
import Words

/// One way the canvas sets a line of text.
public struct TextRole: Sendable {
    let style: TextStyle
    let colour: Color
    /// The colour on the dark ground.
    let nightColour: Color
    /// Whether the line keeps to one line, as the canvas's `nowrap` does.
    let oneLine: Bool
    /// Whether the line heads a part of the page, for VoiceOver.
    let heading: Bool

    /// A role of a style and a colour from the tokens. On the dark ground
    /// the canvas draws the quietest ink in its second night text colour and
    /// the others in its first, unless the role says otherwise. An area makes
    /// the roles only its own screens use in its own folder; a role two areas
    /// share is added here.
    public init(
        _ style: TextStyle, _ colour: Color, night: Color? = nil, oneLine: Bool = false,
        heading: Bool = false
    ) {
        self.style = style
        self.colour = colour
        self.nightColour = night ?? (colour == Palette.ink3 ? Palette.ntext2 : Palette.ntext)
        self.oneLine = oneLine
        self.heading = heading
    }

    /// The role on a ground: its own colour by day, its night colour on the
    /// dark ground.
    public func on(_ ground: Ground) -> TextRole {
        guard ground == .night else { return self }
        return TextRole(
            style, nightColour, night: nightColour, oneLine: oneLine, heading: heading)
    }

    /// A page's title, for a title that is a record's text, such as a job's
    /// name.
    public static let pageTitle = TextRole(.pageTitle, Palette.ink, heading: true)
    /// The line under a page's title that says what the page is for.
    public static let lead = TextRole(.ui(.size16, line: .line26), Palette.ink2)
    /// A quiet line that explains.
    public static let note = TextRole(.ui(.size13Half, line: .line21), Palette.ink3)
    /// The small label over a group of rows.
    public static let label = TextRole(
        .ui(.size13, .medium, line: .line20), Palette.ink3, heading: true)
    /// The words beside a switch in the composer, such as "Private".
    public static let switchLabel = TextRole(
        .ui(.size13Half, .medium, line: .line20), Palette.ink3)
    /// A value that cannot be changed here, said quietly at the right of a row.
    public static let said = TextRole(.ui(.size14, line: .line22), Palette.ink3, oneLine: true)
    /// The title of a row in a list.
    public static let itemTitle = TextRole(.ui(.size15, .medium, line: .line23), Palette.ink)
    /// The line under a row's title.
    public static let itemDetail = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// The name in a pair of a name and its value.
    public static let pairName = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// The value in a pair of a name and its value.
    public static let pairValue = TextRole(.ui(.size14, line: .line22), Palette.ink)
    /// The name in a pair of a chat's details, a step smaller.
    public static let detailName = TextRole(.ui(.size13Half, line: .line21), Palette.ink3)
    /// The value in a pair of a chat's details.
    public static let detailValue = TextRole(.ui(.size13Half, line: .line21), Palette.ink)
    /// The word beside an outcome's dot.
    public static let result = TextRole(
        .ui(.size13Half, line: .line21), Palette.ink2, oneLine: true)
    /// The service's own notice in a chat.
    public static let notice = TextRole(
        .ui(.size14Half, line: .line23), Palette.ink2, night: Palette.ntext2)
    /// A chat's name, in its page's head.
    public static let chatTitle = TextRole(
        .ui(.size14Half, .medium, line: .line22), Palette.ink, oneLine: true)
    /// A message the owner wrote, in its bubble in a chat.
    public static let message = TextRole(.ui(.size15Half, line: .line25), Palette.ink)
    /// Lamplighter's reply in a chat.
    public static let reply = TextRole(.ui(.size15Half, line: .line26), Palette.ink)
    /// A step a run at work has finished, in the chat's list as it works.
    public static let stepDone = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// A quiet mark over a reply, such as that it may be a repeat.
    public static let replyMark = TextRole(
        .ui(.size12Half, .medium, line: .line18), Palette.ink3)
    /// A line across a chat in the service's words, such as where a run
    /// carried on.
    public static let chatLine = TextRole(.ui(.size13, line: .line20), Palette.ink3)
    /// The step a run is at now, in that list.
    public static let stepNow = TextRole(.ui(.size14Half, .medium, line: .line22), Palette.ink)
    /// The name of where outside text came from, over its box.
    public static let outsideSource = TextRole(
        .ui(.size12Half, .medium, line: .line18), Palette.ink3)
    /// A quiet word at the right of a group's label.
    public static let groupNote = TextRole(.ui(.size13, line: .line20), Palette.ink3)
    /// The title of a question card.
    public static let askTitle = TextRole(
        .ui(.size16Half, .semibold, line: .line24), Palette.ink, heading: true)
    /// Why the question is asked.
    public static let askWhy = TextRole(.ui(.size14, line: .line22), Palette.ink2)
    /// An action's value in its box, exactly as it will be done.
    public static let exact = TextRole(.mono(.size13Half, line: .line21), Palette.ink)
    /// The name beside a value in the box of an action, quieter.
    public static let exactName = TextRole(.ui(.size13, line: .line20), Palette.ink3)
    /// The action of a question that has ended, in its one line.
    public static let askedTitle = TextRole(.ui(.size14, .medium, line: .line22), Palette.ink2)
    /// How a question ended, after its action.
    public static let askedHow = TextRole(.ui(.size14, line: .line22), Palette.ink3)
    /// The rule that asked, in a question card's foot.
    public static let askRule = TextRole(.ui(.size13, line: .line20), Palette.ink3)
    /// A step's words in the chat's list of steps.
    public static let step = TextRole(.ui(.size13Half, line: .line21), Palette.ink)
    /// A step's number or size, a step quieter.
    public static let stepAside = TextRole(
        .ui(.size13Half, line: .line21), Palette.ink3, oneLine: true)
    /// A link inside a page.
    public static let link = TextRole(
        .ui(.size13Half, .medium, line: .line22), Palette.ink2, oneLine: true)
    /// The small heading in a side menu, over its chats or its pages.
    public static let sideHeading = TextRole(
        .ui(.size12, .medium, line: .line18), Palette.ink3, heading: true)
    /// The quiet line in a side menu in place of rows there are none of yet.
    public static let sideNote = TextRole(.ui(.size13Half, line: .line20), Palette.ink3)
    /// The link back to the page above.
    public static let back = TextRole(.ui(.size13Half, line: .line20), Palette.ink3)
    /// The sentence that explains a part of a chat's details.
    public static let detailText = TextRole(.ui(.size14, line: .line22), Palette.ink2)
    /// What one step did, at the head of its panel.
    public static let stepTitle = TextRole(
        .ui(.size15, .medium, line: .line23), Palette.ink, heading: true)
    /// When a step ran, and a quiet note in its panel.
    public static let stepWhen = TextRole(.ui(.size13Half, line: .line21), Palette.ink3)
    /// A saved line in a code box: a call, an argument, a result.
    public static let codeLine = TextRole(.mono(.size13, line: .line20), Palette.ink)
    /// The tool's name at the top of a saved call.
    public static let codeTool = TextRole(.mono(.size13, .medium, line: .line20), Palette.ink)
    /// An argument's name beside its value, quieter.
    public static let codeName = TextRole(.mono(.size13, line: .line20), Palette.ink3)
    /// The title of a part that opens only when asked.
    public static let closedTitle = TextRole(
        .ui(.size13Half, .medium, line: .line21), Palette.ink, oneLine: true)
    /// The quiet words beside it, on what the part is.
    public static let closedNote = TextRole(.ui(.size13, line: .line20), Palette.ink3)
}

extension View {
    /// Sets this view's text in one of the canvas's roles.
    public func role(_ role: TextRole) -> some View {
        textStyle(role.style)
            .foregroundStyle(role.colour)
            .fixedSize(horizontal: role.oneLine, vertical: false)
            .accessibilityAddTraits(role.heading ? .isHeader : [])
    }
}

/// Words the app wrote, set in one of the canvas's roles.
public struct Phrase: View {
    let words: AppWords
    let textRole: TextRole

    /// The words in a role.
    public init(_ words: AppWords, _ role: TextRole) {
        self.words = words
        self.textRole = role
    }

    /// The words, as a text view in the role.
    public var body: some View {
        Text(verbatim: words.text).role(textRole)
    }
}
