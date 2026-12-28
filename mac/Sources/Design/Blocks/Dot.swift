// The canvas's only marks: a small dot, ring or square, always beside a word
// that says the same, so the mark is never the only way to tell. VoiceOver
// reads the word, so the mark is left out of the accessibility tree.

import SwiftUI
import Words

/// What a dot says.
public enum DotKind: Sendable, CaseIterable {
    /// Passed.
    case pass
    /// Passed, at a lighter level of checking: a ring.
    case light
    /// Failed: a small square, so it differs by shape as well as colour.
    case fail
    /// Not known: a grey ring.
    case unknown
    /// Needs the owner.
    case needs
    /// Waiting, nothing to do.
    case idle
    /// Working now, with a halo.
    case work
    /// The step happening now in a list of steps, with a fainter, wider
    /// ring.
    case now
    /// The light ring on the dark ground.
    case nightLight
    /// The lamp while Lamplighter runs well.
    case lamp
    /// The lamp while the service itself needs the owner.
    case lampNeeds
    /// The lamp while all work is kept on this Mac: lit, with a closed ring.
    case lampHold
}

/// A dot's size, in points. The canvas draws its dots at these six.
public enum DotSize: CGFloat, Sendable, CaseIterable {
    case size6 = 6
    case size7 = 7
    case size8 = 8
    case size9 = 9
    case size10 = 10
    case size12 = 12
}

/// One of the canvas's marks. Beside words that say the same, it is hidden
/// from VoiceOver; a dot that stands alone is handed the words VoiceOver
/// says for it, so its state is never colour alone.
public struct Dot: View {
    let kind: DotKind
    let size: DotSize
    let said: AppWords?
    @Environment(\.accessibilityDifferentiateWithoutColor) private var withoutColour

    /// A mark of a kind, 8 points unless told, and what VoiceOver says for
    /// it when no words beside it say the same.
    public init(_ kind: DotKind, size: DotSize = .size8, said: AppWords? = nil) {
        self.kind = kind
        self.size = size
        self.said = said
    }

    /// The mark, with its halo drawn round it without taking room.
    public var body: some View {
        let drawn =
            mark
            .frame(width: size.rawValue, height: size.rawValue)
            .background { halo }
        if let said {
            drawn.accessibilityElement().accessibilityLabel(Text(verbatim: said.text))
        } else {
            drawn.accessibilityHidden(true)
        }
    }

    /// A ring's line is 2 points, inside the mark's size, as the canvas
    /// draws it.
    @ViewBuilder private var mark: some View {
        switch kind {
        case .pass, .lamp, .lampHold: Circle().fill(Palette.teal)
        case .light: Circle().strokeBorder(Palette.teal, lineWidth: 2)
        case .fail: RoundedRectangle(cornerRadius: Radius.mark).fill(Palette.fail)
        case .unknown: Circle().strokeBorder(Palette.ink3, lineWidth: 2)
        // With the Mac's Differentiate Without Color on, what needs the owner
        // is a diamond, so it differs from a pass by shape as well.
        case .needs, .lampNeeds:
            if withoutColour {
                RoundedRectangle(cornerRadius: Radius.mark).fill(Palette.amber)
                    .rotationEffect(.degrees(45)).scaleEffect(0.8)
            } else {
                Circle().fill(Palette.amber)
            }
        case .idle: Circle().fill(Palette.soft)
        case .work, .now: Circle().fill(Palette.teal)
        case .nightLight: Circle().strokeBorder(Palette.ntext2, lineWidth: 2)
        }
    }

    /// The halo outside the mark: the canvas's spread shadows.
    @ViewBuilder private var halo: some View {
        switch kind {
        case .work: Circle().fill(Palette.workHalo).padding(-3)
        case .now: Circle().fill(Palette.nowHalo).padding(-4)
        case .lamp: Circle().fill(Palette.lampHalo).padding(-4)
        case .lampNeeds: Circle().fill(Palette.lampNeedsHalo).padding(-4)
        case .lampHold:
            // A gap of the page's white, then a closed teal ring.
            ZStack {
                Circle().fill(Palette.teal).padding(-4)
                Circle().fill(Palette.bg).padding(-2)
            }
        default: EmptyView()
        }
    }
}
