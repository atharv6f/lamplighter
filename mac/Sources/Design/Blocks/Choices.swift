// The canvas's small controls that choose: a pick button that opens a list, a
// setting's choice drawn as its words alone, a chip inside the composer, and a
// pill under the home page's composer. Each is a style for a SwiftUI button, so the screen gives the
// action and the label, which may be a record's text.

import SwiftUI

/// A choice that opens a list: the choice, then a mark that a list opens.
public struct PickButtonStyle: ButtonStyle {
    /// The button.
    public func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: Space.related) {
            configuration.label.foregroundStyle(Palette.ink)
            IconView(.down, size: .size14).foregroundStyle(Palette.ink3)
        }
        .textStyle(.body)
        .fixedSize()
        .padding(.top, Space.related)
        .padding(.bottom, Space.related)
        .padding(.leading, Space.inCard)
        .padding(.trailing, Space.blocks)
        .frame(minHeight: 34)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.sheet))
        .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.line))
        .contentShape(RoundedRectangle(cornerRadius: Radius.control))
    }
}

/// What can be pressed at the right of a setting's row: words with no box round
/// them. With a list behind it, it carries the mark that a list opens.
public struct SettingWordStyle: ButtonStyle {
    let opensList: Bool
    @Environment(\.isEnabled) private var isEnabled

    /// The words, then the mark. While it can't be pressed it is paler, since
    /// there is no box to change.
    public func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: Space.related) {
            configuration.label
            if opensList { IconView(.down, size: .size13) }
        }
        .textStyle(.reading)
        .foregroundStyle(configuration.isPressed ? Palette.ink : Palette.ink3)
        .opacity(isEnabled ? 1 : 0.5)
        .fixedSize()
        .contentShape(Rectangle())
    }
}

/// A small choice inside the box the owner types in. With a list behind it,
/// it carries the mark that a list opens. The canvas draws it on the day's
/// ground only, so it has no night colours.
public struct ChipStyle: ButtonStyle {
    let opensList: Bool

    /// The chip.
    public func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: Space.related) {
            configuration.label.foregroundStyle(Palette.ink2)
            if opensList {
                IconView(.down, size: .size13).foregroundStyle(Palette.ink3)
            }
        }
        .textStyle(.body)
        .fixedSize()
        .padding(.vertical, Space.inControl)
        .padding(.leading, Space.blocks)
        .padding(.trailing, opensList ? Space.related : Space.blocks)
        .frame(minHeight: 30)
        .background(Capsule().fill(Palette.sheet))
        .overlay(Capsule().strokeBorder(Palette.line))
        .contentShape(Capsule())
    }
}

/// A short way in, under the home page's composer.
public struct PillStyle: ButtonStyle {
    /// The pill.
    public func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .textStyle(.body)
            .foregroundStyle(Palette.ink2)
            .fixedSize()
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.inCard)
            .background(Capsule().fill(Palette.sheet))
            .overlay(Capsule().strokeBorder(Palette.line))
            .contentShape(Capsule())
    }
}

extension ButtonStyle where Self == PickButtonStyle {
    /// A choice that opens a list.
    public static var pick: Self { PickButtonStyle() }
}

extension ButtonStyle where Self == SettingWordStyle {
    /// A setting's choice: what is chosen, and the mark that a list opens.
    public static var settingChoice: Self { SettingWordStyle(opensList: true) }
    /// Something to do to a setting, such as Remove.
    public static var settingWord: Self { SettingWordStyle(opensList: false) }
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
