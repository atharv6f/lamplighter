// The "Look" button in an artifact's head, and its menu.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The button that gives an artifact other colors, typefaces and sizes.
struct LookMenu: View {
    let shown: ShownArtifact
    /// Called once the artifact has the look.
    let changed: () async -> Void
    /// Starts the owner's next message in the chat beside it. Nil with no chat.
    let begin: ((String) -> Void)?
    @State private var open = false
    @State private var change: LookChange

    init(
        shown: ShownArtifact, acts: ActRunner, changed: @escaping () async -> Void,
        begin: ((String) -> Void)?
    ) {
        self.shown = shown
        self.changed = changed
        self.begin = begin
        _change = State(initialValue: LookChange(acts: acts))
    }

    /// A page a model wrote brings its own style, so no look changes it.
    static func isFor(_ type: ArtifactType) -> Bool {
        [.document, .sheet, .slides, .whiteboard].contains(type)
    }

    var body: some View {
        Button {
            change.startAgain()
            open.toggle()
        } label: {
            Text(verbatim: LookWords.look.text)
        }
        .buttonStyle(.canvas(.line, height: .small))
        .overlay(alignment: .topTrailing) {
            if open { menu.fixedSize().offset(y: 40) }
        }
    }

    private var menu: some View {
        PageMenu(close: { open = false }) {
            ForEach(LookWords.offered, id: \.look) { offered in
                MenuEntry(offered.name) {
                    Task {
                        // The reason stands in the menu, also when it was
                        // closed meanwhile.
                        open = await !change.give(offered.look, to: shown)
                        guard !open else { return }
                        await changed()
                    }
                }
            }
            if let problem = change.problem {
                RecordTextView(problem, role: .note)
                    .padding(.horizontal, Space.blocks)
                    .padding(.bottom, Space.related)
            }
            if let begin {
                MenuRule()
                MenuEntry(LookWords.describe) {
                    open = false
                    begin(LookWords.start(for: shown.artifact))
                    typeInTheComposer()
                }
            }
        }
    }
}
