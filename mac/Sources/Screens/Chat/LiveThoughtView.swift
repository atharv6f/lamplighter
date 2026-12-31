// What a model thinks, as it thinks it: the last lines while it goes on, and
// once it is over one line that opens to all of it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The live thinking of a chat's model call. Only this view reads the
/// thought, so a new piece draws this view again and not the whole page.
struct LiveThoughtView: View {
    let live: LiveThought

    var body: some View {
        ThoughtSoFarView(thinking: live.thinking, linesInView: 6)
    }
}

/// A thought so far. Its line opens it whole, and closes it again.
struct ThoughtSoFarView: View {
    let thinking: ThoughtSoFar
    /// How many of its last lines are in view while it goes on.
    let linesInView: Int
    @State private var opened = false
    @Environment(\.ground) private var ground

    var body: some View {
        IconLine {
            IconView(.thought).foregroundStyle(Palette.ink3)
        } content: {
            FoldLine(open: $opened) {
                Phrase(thinking.words, TextRole.chatStep.on(ground))
            }
            if opened {
                words.padding(.bottom, Space.related)
            } else if thinking.until == nil {
                LastLines(count: linesInView, lineHeight: TextRole.chatStep.lineHeight) { words }
            }
        }
    }

    private var words: some View {
        WrittenText(
            thinking.text, roles: .chatStepSaid, outsideLabel: ShellWords.fromOutside
        )
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The last lines of a text that grows, with the line above them fading out,
/// so its newest words are always in view and the page below stays in place.
private struct LastLines<Content: View>: View {
    let count: Int
    let lineHeight: CGFloat
    @ViewBuilder let content: Content
    @State private var whole: CGFloat = 0

    var body: some View {
        let most = CGFloat(count) * lineHeight
        content
            .fixedSize(horizontal: false, vertical: true)
            .onGeometryChange(for: CGFloat.self, of: \.size.height) { whole = $0 }
            .frame(height: whole == 0 ? nil : min(whole, most), alignment: .bottom)
            .clipped()
            .mask {
                VStack(spacing: 0) {
                    // Between two paragraphs only the feet of a line are left at the
                    // top, and those are hidden whole.
                    LinearGradient(
                        stops: [
                            .init(color: whole > most ? .clear : .black, location: 0.35),
                            .init(color: .black, location: 1),
                        ], startPoint: .top, endPoint: .bottom
                    )
                    .frame(height: lineHeight)
                    Color.black
                }
            }
    }
}
