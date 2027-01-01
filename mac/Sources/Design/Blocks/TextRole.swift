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
    /// How far apart its lines stand.
    public var lineHeight: CGFloat { style.lineHeight }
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
    public static let lead = TextRole(.reading, Palette.ink2)
    /// A quiet line that explains.
    public static let note = TextRole(.body, Palette.ink3)
    /// The small label over a group of rows.
    public static let label = TextRole(.small.semibold, Palette.ink3, heading: true)
    /// The words beside a control in the composer, such as the repos picked.
    public static let switchLabel = TextRole(.body, Palette.ink3)
    /// A value that cannot be changed here, said quietly at the right of a row.
    public static let said = TextRole(.body, Palette.ink3, oneLine: true)
    /// The name of a setting, at the left of its row.
    public static let settingName = TextRole(.reading, Palette.ink)
    /// What a setting is now, at the right of its row.
    public static let settingValue = TextRole(.reading, Palette.ink3, oneLine: true)
    /// The label over a group of settings.
    public static let settingsLabel = TextRole(.body, Palette.ink3, heading: true)
    /// The title of a row in a list.
    public static let itemTitle = TextRole(.body.semibold, Palette.ink)
    /// The line under a row's title.
    public static let itemDetail = TextRole(.small, Palette.ink3)
    /// The name in a pair of a name and its value.
    public static let pairName = TextRole(.body, Palette.ink3)
    /// The value in a pair of a name and its value.
    public static let pairValue = TextRole(.body, Palette.ink)
    /// The name in a pair of a chat's details.
    public static let detailName = TextRole(.body, Palette.ink3)
    /// The value in a pair of a chat's details.
    public static let detailValue = TextRole(.body, Palette.ink)
    /// The word beside an outcome's dot.
    public static let result = TextRole(.body, Palette.ink2, oneLine: true)
    /// The service's own notice in a chat.
    public static let notice = TextRole(.body, Palette.ink2, night: Palette.ntext2)
    /// The name of where outside text came from, over its box.
    public static let outsideSource = TextRole(.small.semibold, Palette.ink3)
    /// A quiet word at the right of a group's label.
    public static let groupNote = TextRole(.small, Palette.ink3)
    /// The title of a question card.
    public static let askTitle = TextRole(.title, Palette.ink, heading: true)
    /// The heading of one part of a card, such as a step to do.
    public static let partTitle = TextRole(.heading, Palette.ink, heading: true)
    /// Why the question is asked.
    public static let askWhy = TextRole(.body, Palette.ink2)
    /// An action's value in its box, exactly as it will be done.
    public static let exact = TextRole(.code, Palette.ink)
    /// The name beside a value in the box of an action, quieter.
    public static let exactName = TextRole(.body, Palette.ink3)
    /// The action of a question that has ended, in its one line.
    public static let askedTitle = TextRole(.body.semibold, Palette.ink2)
    /// How a question ended, after its action.
    public static let askedHow = TextRole(.body, Palette.ink3)
    /// The rule that asked, in a question card's foot.
    public static let askRule = TextRole(.small, Palette.ink3)
    /// A step's number or size, quieter.
    public static let stepAside = TextRole(.body, Palette.ink3, oneLine: true)
    /// A link inside a page.
    public static let link = TextRole(.body, Palette.ink2, oneLine: true)
    /// The small heading in a side menu, over its chats or its pages.
    public static let sideHeading = TextRole(.small.semibold, Palette.ink3, heading: true)
    /// "Needs you", on a card.
    public static let needsYou = TextRole(.body.semibold, Palette.amberInk, heading: true)
    /// The name of a chat, a job or an account that needs the owner.
    public static let sideNeedName = TextRole(.body, Palette.ink)
    /// What it needs, under its name.
    public static let sideNeed = TextRole(.small, Palette.amberInk)
    /// The same, as it was saved when the service stopped.
    public static let sideNeedSaved = TextRole(.small, Palette.ink3)
    /// The quiet line in a side menu in place of rows there are none of yet.
    public static let sideNote = TextRole(.body, Palette.ink3)
    /// The link back to the page above.
    public static let back = TextRole(.body, Palette.ink3)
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
    /// The icon before the words, for an act such as Copy.
    var icon: Icon?

    /// The words in a role.
    public init(_ words: AppWords, _ role: TextRole) {
        self.words = words
        self.textRole = role
    }

    /// The words in a role after an icon, when there is one, in the same
    /// colour.
    public init(_ words: AppWords, _ role: TextRole, icon: Icon?) {
        self.init(words, role)
        self.icon = icon
    }

    /// The words, as a text view in the role, after the icon.
    public var body: some View {
        if let icon {
            HStack(spacing: Space.inControl) {
                IconView(icon, size: .size13)
                Text(verbatim: words.text)
            }
            .role(textRole)
        } else {
            Text(verbatim: words.text).role(textRole)
        }
    }
}
