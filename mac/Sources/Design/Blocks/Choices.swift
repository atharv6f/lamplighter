// The canvas's three small controls that choose: a pick button that opens a
// list, a chip inside the composer, and a pill under the home page's
// composer. Each is a style for a SwiftUI button, so the screen gives the
// action and the label, which may be a record's text.

import SwiftUI

/// A choice that opens a list: the choice, then a mark that a list opens.
public struct PickButtonStyle: ButtonStyle {
    /// The button.
    public func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 8) {
            configuration.label.foregroundStyle(Palette.ink)
            IconView(.down, size: .size14).foregroundStyle(Palette.ink3)
        }
        .textStyle(.ui(.size14, .medium, line: .line20))
        .fixedSize()
        .padding(.top, 6)
        .padding(.bottom, 6)
        .padding(.leading, 14)
        .padding(.trailing, 10)
        .frame(minHeight: 34)
        .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.bg))
        .overlay(RoundedRectangle(cornerRadius: Radius.r10).strokeBorder(Palette.line))
        .contentShape(RoundedRectangle(cornerRadius: Radius.r10))
    }
}

/// A small choice inside the box the owner types in. With a list behind it,
/// it carries the mark that a list opens. The canvas draws it on the day's
/// ground only, so it has no night colours.
public struct ChipStyle: ButtonStyle {
    let opensList: Bool

    /// The chip.
    public func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 6) {
            configuration.label.foregroundStyle(Palette.ink2)
            if opensList {
                IconView(.down, size: .size13).foregroundStyle(Palette.ink3)
            }
        }
        .textStyle(.ui(.size13Half, .medium, line: .line20))
        .fixedSize()
        .padding(.vertical, 4)
        .padding(.leading, 12)
        .padding(.trailing, opensList ? 8 : 12)
        .frame(minHeight: 30)
        .background(Capsule().fill(Palette.bg))
        .overlay(Capsule().strokeBorder(Palette.line))
        .contentShape(Capsule())
    }
}

/// A short way in, under the home page's composer.
public struct PillStyle: ButtonStyle {
    /// The pill.
    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .textStyle(.ui(.size14, .medium, line: .line20))
            .foregroundStyle(Palette.ink2)
            .fixedSize()
            .padding(.vertical, 8)
            .padding(.horizontal, 16)
            .background(Capsule().fill(Palette.bg))
            .overlay(Capsule().strokeBorder(Palette.line))
            .contentShape(Capsule())
    }
}

extension ButtonStyle where Self == PickButtonStyle {
    /// A choice that opens a list.
    public static var pick: Self { PickButtonStyle() }
}

extension ButtonStyle where Self == ChipStyle {
    /// A chip that opens a list of choices.
    public static var chip: Self { ChipStyle(opensList: true) }
    /// A chip with nothing more to choose: it only names what was chosen.
    public static var fixedChip: Self { ChipStyle(opensList: false) }
}

extension ButtonStyle where Self == PillStyle {
    /// A pill under the home page's composer.
    public static var pill: Self { PillStyle() }
}
