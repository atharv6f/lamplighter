// An artifact's title over its page, and the field it is renamed in.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The title of an artifact, or the field in its place while it is renamed.
struct ArtifactTitle: View {
    let title: String
    @Bindable var rename: ArtifactRename
    @FocusState private var typing: Bool

    var body: some View {
        if rename.typed == nil {
            RecordTextView(RecordText(title), role: .artifactTitle).lineLimit(1)
        } else {
            TextField(text: $rename.typed.typedName) {
                Text(verbatim: ArtifactWords.title.text)
            }
            .labelsHidden()
            .fieldLook()
            .frame(minWidth: 120, maxWidth: 400)
            .accessibilityLabel(Text(verbatim: ArtifactWords.title.text))
            .focused($typing)
            .takesTheKeyboard($typing)
            // The chat beside it would take the keys.
            .takesTheKeyboardFromTheComposer()
            .onSubmit { Task { await rename.save() } }
            .onExitCommand(perform: rename.cancel)
        }
    }
}

/// Under the bar while an artifact is renamed: which keys save and cancel,
/// and why a title wasn't saved.
struct ArtifactRenameLines: View {
    let rename: ArtifactRename
    let zone: DrawingZone

    var body: some View {
        if rename.typed != nil, let act = rename.act {
            VStack(alignment: .leading, spacing: Space.related) {
                Phrase(ChatsInOrderWords.namingHint, .menuHint)
                PageActAfter(control: act, zone: zone, pressAgain: nil)
                if act.state == .ended(.notSent) {
                    Phrase(ChatsInOrderWords.nameNotSaved, .note)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, Space.related)
            .padding(.leading, Space.parts)
            .padding(.trailing, Space.cards)
            .overlay(alignment: .bottom) { Rectangle().fill(Palette.line).frame(height: 1) }
        }
    }
}
