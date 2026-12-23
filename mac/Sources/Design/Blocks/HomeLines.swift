// The lines under the home page's greeting. The first says everything that
// needs the owner, counted once, with the place of each, and each place opens
// its page. The second, quieter, says what else is worth knowing, and opens
// where it is.

import SwiftUI
import Words

/// A piece of the line of what needs the owner: words, or a place that opens
/// its page.
public enum LinePart {
    /// Words, which wrap as a sentence does.
    case words(AppWords)
    /// A place's name, which opens the place.
    case place(AppWords, open: () -> Void)
}

/// The line of what needs the owner, after the needs-you dot.
public struct NeedsYouLine: View {
    let parts: [LinePart]

    /// The line, as its pieces in order. The words carry their own spaces
    /// and stops; the places are names alone.
    public init(_ parts: [LinePart]) {
        self.parts = parts
    }

    /// The dot, then the sentence, wrapping between words. VoiceOver hears
    /// the sentence as one, and offers each place as an action of its own.
    public var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            // The dot sits in the middle of the first line, which is 24
            // points high.
            Dot(.needs).padding(.top, Space.related).accessibilityHidden(true)
            FlowRow(spacing: 0, lineSpacing: 0) {
                ForEach(Array(Self.pieces(of: parts).enumerated()), id: \.offset) { _, piece in
                    pieceView(piece).padding(.trailing, piece.spaceAfter ? wordSpace : 0)
                }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Text(verbatim: sentence))
        // Read as text, with the places as its actions: an element made
        // here has no role of its own, which VoiceOver cannot name.
        .accessibilityAddTraits(.isStaticText)
        .accessibilityActions {
            ForEach(Array(places.enumerated()), id: \.offset) { _, place in
                Button(action: place.open) { Text(verbatim: place.name) }
            }
        }
    }

    /// The room a space takes: about a quarter of the line's size, as a
    /// space of its typeface does.
    private var wordSpace: CGFloat { 4 }

    /// One word, or one place, for the row to wrap between. The space after
    /// it is part of it, so a stop or a comma straight after a place stays
    /// beside the place, and a space at a line's end is not seen.
    struct Piece {
        let text: String
        let open: (() -> Void)?
        let spaceAfter: Bool
    }

    /// The parts as pieces: each words part split at its spaces, so the row
    /// wraps between words as text does, and each place whole.
    static func pieces(of parts: [LinePart]) -> [Piece] {
        var pieces: [Piece] = []
        for part in parts {
            switch part {
            case .words(let words):
                let text = words.text
                if text.hasPrefix(" "), let before = pieces.popLast() {
                    pieces.append(Piece(text: before.text, open: before.open, spaceAfter: true))
                }
                let tokens = text.split(separator: " ")
                for (index, token) in tokens.enumerated() {
                    let spaceAfter = index < tokens.count - 1 || text.hasSuffix(" ")
                    pieces.append(Piece(text: String(token), open: nil, spaceAfter: spaceAfter))
                }
            case .place(let name, let open):
                pieces.append(Piece(text: name.text, open: open, spaceAfter: false))
            }
        }
        return pieces
    }

    @ViewBuilder private func pieceView(_ piece: Piece) -> some View {
        if let open = piece.open {
            Button(action: open) {
                Text(verbatim: piece.text)
                    .textStyle(.reading.semibold)
                    .foregroundStyle(Palette.ink)
            }
            .buttonStyle(.press(.link))
        } else {
            Text(verbatim: piece.text)
                .textStyle(.reading)
                .foregroundStyle(Palette.ink2)
        }
    }

    /// The whole sentence, for VoiceOver.
    private var sentence: String {
        parts.map { part in
            switch part {
            case .words(let words): words.text
            case .place(let name, _): name.text
            }
        }
        .joined()
    }

    private var places: [(name: String, open: () -> Void)] {
        parts.compactMap { part in
            guard case .place(let name, let open) = part else { return nil }
            return (name.text, open)
        }
    }
}

/// The quieter line under the line of what needs the owner. It may name a
/// job or a run, which the service gave, so the screen hands it in as a view.
public struct QuietLine<Content: View>: View {
    let open: () -> Void
    let content: Content

    /// The line, and what pressing it opens.
    public init(open: @escaping () -> Void, @ViewBuilder content: () -> Content) {
        self.open = open
        self.content = content()
    }

    /// The line, balanced over its lines and no wider than the canvas lets it.
    public var body: some View {
        Button(action: open) {
            content
                .textStyle(.body)
                .foregroundStyle(Palette.ink3)
                .multilineTextAlignment(.center)
                .frame(maxWidth: 560)
        }
        .buttonStyle(.press(.link))
    }
}
