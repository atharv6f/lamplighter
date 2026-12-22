// The view that draws a marked text: words the service sent with who wrote
// them and where its unseen characters are. It is one of the two views that
// may take a text's characters out, and it draws them character for
// character, never formatted, but for a text the model wrote that a page
// asks for in its forms, such as a reply, which it draws in the forms the
// core's parser read once they are in. Text from outside is always drawn in the box
// for outside text, and so is a text whose source this app does not know, so
// no screen can forget to set it apart.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A marked text in a role: selectable, or on one line inside a row.
struct MarkedTextView: View {
    let text: MarkedText
    let role: TextRole
    /// Where an outside text came from, as the box's label says it.
    let outsideLabel: AppWords
    private let look: Look
    /// A reply's body in its forms, once the parser has read them.
    private var formatted: FormattedForms?
    /// The word a search found, marked where the text is selectable.
    @Environment(\.foundWord) private var foundWord

    /// How the text is set: as its source says, on a row's line, always
    /// in the box for outside text, or bare inside a box the page drew.
    private enum Look {
        case bySource, inRow, boxed, inBox
    }

    /// The text, selectable, in a role. `outsideLabel` names where it came
    /// from, should it come from outside.
    init(_ text: MarkedText, role: TextRole, outsideLabel: AppWords) {
        self.text = text
        self.role = role
        self.outsideLabel = outsideLabel
        look = .bySource
    }

    /// The text, selectable, always in the box for outside text whatever
    /// its source says, for a text a page sets apart by what it is, such as
    /// the text a held fact came after.
    init(boxed text: MarkedText, role: TextRole, outsideLabel: AppWords) {
        self.text = text
        self.role = role
        self.outsideLabel = outsideLabel
        look = .boxed
    }

    /// The text on one line inside a row a press must reach, such as a
    /// chat's first words in the side menu: not selectable, and a text from
    /// outside led by where it came from, since a row has no room for the box.
    init(inRow text: MarkedText, role: TextRole, outsideLabel: AppWords) {
        self.text = text
        self.role = role
        self.outsideLabel = outsideLabel
        look = .inRow
    }

    /// The text, selectable, inside the box for outside text that the page
    /// drew itself around it and its notes, under its own line of where it
    /// came from, so it is not boxed twice.
    init(inBox text: MarkedText, role: TextRole) {
        self.text = text
        self.role = role
        outsideLabel = ""
        look = .inBox
    }

    /// The body of a reply: in the forms the parser read, once they are
    /// in, and plain until then or when the parser left it plain.
    init(reply text: MarkedText, blocks: [TextBlock]?, roles: ReplyRoles, outsideLabel: AppWords) {
        self.init(text, role: roles.body, outsideLabel: outsideLabel)
        formatted = blocks.map { FormattedForms(blocks: $0, roles: roles) }
    }

    var body: some View {
        if look == .inRow {
            Text(Self.rowLine(text, outsideLabel: outsideLabel)).role(role)
        } else if let formatted, text.source == .model {
            FormattedReply(blocks: formatted.blocks, roles: formatted.roles)
        } else if look == .inBox || (look == .bySource && Self.isOwnersOrAgents(text.source)) {
            selectable
        } else {
            OutsideBox(from: outsideLabel) { selectable }
        }
    }

    private var selectable: SelectableText {
        SelectableText(shown: ShownText(pieces(of: text), role: role).marking(foundWord))
    }

    /// Whether the text is drawn as the owner's, the agent's or the app's
    /// plain words. Any other source is drawn as outside.
    static func isOwnersOrAgents(_ source: TextSource) -> Bool {
        [.you, .model, .harness].contains(source)
    }

    /// The text as a copy gives it, the way a selection of the whole of it
    /// copies: each unseen character spelled out as its name in brackets.
    static func copy(of text: MarkedText) -> String {
        ShownText.copy(of: ShownText(pieces(of: text), role: .exact).drawn)
    }

    /// The text as one row's line: its pieces, led by where it came from when
    /// it is not the owner's, the agent's or the app's.
    static func rowLine(_ text: MarkedText, outsideLabel: AppWords) -> AttributedString {
        leadingOutside(
            RecordTextView.drawn(pieces(of: text)), source: text.source, outsideLabel: outsideLabel)
    }

    /// A text drawn for a row, led by where it came from when it is not the
    /// owner's, the agent's or the app's.
    static func leadingOutside(
        _ drawn: AttributedString, source: TextSource, outsideLabel: AppWords
    )
        -> AttributedString
    {
        guard !isOwnersOrAgents(source) else { return drawn }
        return AttributedString(outsideLabel.text + ": ") + drawn
    }

    /// A line over a box of outside text: the label always, then the text
    /// when there is one, whoever wrote it, since the box's own text says
    /// nothing of where it came from.
    static func ledLine(_ text: MarkedText?, label: AppWords) -> AttributedString {
        guard let text, !text.text.isEmpty else { return AttributedString(label.text) }
        return AttributedString(label.text + ": ") + RecordTextView.drawn(pieces(of: text))
    }
}

/// A reply's blocks with the roles to set them in.
private struct FormattedForms {
    let blocks: [TextBlock]
    let roles: ReplyRoles
}
