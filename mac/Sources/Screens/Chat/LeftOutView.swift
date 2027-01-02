// The quiet line under a search that passed over things kept on this Mac. It
// opens to their names, each with a press that puts it in the next message.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What a row's searches left out.
struct LeftOutView: View {
    let left: LeftOut
    /// The open chat, or none where nothing can be sent.
    let chat: OpenChat?
    @State private var opened: Bool

    /// The line, opened where a picture shows the names.
    init(left: LeftOut, chat: OpenChat?, opened: Bool = false) {
        self.left = left
        self.chat = chat
        _opened = State(initialValue: opened)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            WorkNoteLine(icon: .thisMac, tint: Palette.ink3, words: left.words) {
                TextLink(opened ? LeftOutWords.hide : LeftOutWords.show) { opened.toggle() }
            }
            if opened {
                ForEach(left.things.indices, id: \.self) { index in
                    line(left.things[index])
                }
                .padding(.leading, StepLayout.iconWidth + Space.blocks)
            }
        }
    }

    private func line(_ thing: LeftOutThing) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Space.blocks) {
            // The line above says that these are the owner's own, by name.
            Text(MarkedTextView.drawn(thing.title)).role(.chatStep).lineLimit(1)
            if let chat, chat.canUse(thing) {
                TextLink(LeftOutWords.useHere) { chat.use(thing) }
            }
        }
        .frame(minHeight: StepLayout.lineHeight)
    }
}
