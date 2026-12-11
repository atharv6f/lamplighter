// The view that draws a marked text: words the service sent with who wrote
// them and where its unseen characters are. It is one of the two views that
// may take a text's characters out, and it draws them character for
// character, never formatted. Text from outside is always drawn in the box
// for outside text, and so is a text whose source this app does not know, so
// no screen can forget to set it apart.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A marked text, selectable, in a role.
struct MarkedTextView: View {
    let text: MarkedText
    let role: TextRole
    /// Where an outside text came from, as the box's label says it.
    let outsideLabel: AppWords

    /// The text in a role. `outsideLabel` names where it came from, should it
    /// come from outside.
    init(_ text: MarkedText, role: TextRole, outsideLabel: AppWords) {
        self.text = text
        self.role = role
        self.outsideLabel = outsideLabel
    }

    var body: some View {
        let shown = SelectableText(shown: ShownText(pieces(of: text), role: role))
        if Self.isOwnersOrAgents(text.source) {
            shown
        } else {
            OutsideBox(from: outsideLabel) { shown }
        }
    }

    /// Whether the text is drawn as the owner's, the agent's or the app's
    /// plain words. Any other source is drawn as outside.
    static func isOwnersOrAgents(_ source: TextSource) -> Bool {
        [.you, .model, .harness].contains(source)
    }
}
