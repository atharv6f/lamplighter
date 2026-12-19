// A text Lamplighter wrote outside a chat, such as a job's reply or a
// skill's steps, drawn in the forms the core's parser read, as a chat's
// reply is. Its forms are worked out once for the view: a short text at
// once, a long one off the main actor and plain until then. Only the
// model's words are formatted; any other text is drawn as it always was,
// outside text in its box.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// A text the model wrote, formatted, or drawn plain while it is not.
struct WrittenText<Plain: View>: View {
    let text: MarkedText
    let roles: ReplyRoles
    let outsideLabel: AppWords
    /// How the page draws the text while it has no forms: a long text not
    /// yet parsed, or one the parser left plain.
    let plain: () -> Plain
    @State private var forms = TextForms()
    @Environment(\.ground) private var ground

    /// The text, drawn by `plain` while it has no forms.
    init(
        _ text: MarkedText, roles: ReplyRoles, outsideLabel: AppWords,
        @ViewBuilder plain: @escaping () -> Plain
    ) {
        self.text = text
        self.roles = roles
        self.outsideLabel = outsideLabel
        self.plain = plain
    }

    var body: some View {
        Group {
            if let blocks = forms.blocks(of: text) {
                MarkedTextView(
                    reply: text, blocks: blocks, roles: roles.on(ground),
                    outsideLabel: outsideLabel)
            } else {
                plain()
            }
        }
        .task(id: text) { await forms.parse(text) }
    }
}

extension WrittenText where Plain == MarkedTextView {
    /// The text, drawn as a marked text in its body's role while it has no
    /// forms.
    init(_ text: MarkedText, roles: ReplyRoles, outsideLabel: AppWords) {
        self.init(text, roles: roles, outsideLabel: outsideLabel) {
            MarkedTextView(text, role: roles.body, outsideLabel: outsideLabel)
        }
    }
}
