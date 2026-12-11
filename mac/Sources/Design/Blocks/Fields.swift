// The canvas's fields: one line, and a box of several lines. Each is a look
// put on SwiftUI's own text field or text editor, so typing, selection and
// VoiceOver are the Mac's own.

import SwiftUI

extension View {
    /// The look of a one-line field.
    public func fieldLook() -> some View {
        fieldLook(in: .ui(.size14Half, line: .line22))
    }

    /// The look of a one-line field for code, or for a name the app does
    /// not know, set in the mono typeface.
    public func monoFieldLook() -> some View {
        fieldLook(in: .mono(.size14Half, line: .line22))
    }

    private func fieldLook(in style: TextStyle) -> some View {
        textFieldStyle(.plain)
            .textStyle(style)
            .foregroundStyle(Palette.ink)
            .padding(.vertical, 8)
            .padding(.horizontal, 14)
            .frame(minHeight: 40)
            .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.bg))
            .overlay(RoundedRectangle(cornerRadius: Radius.r10).strokeBorder(Palette.line))
    }

    /// The look of a box of several lines, tall enough for `lines` of them.
    public func textAreaLook(lines: Int = 3) -> some View {
        textStyle(.ui(.size14Half, line: .line23))
            .foregroundStyle(Palette.ink)
            .scrollContentBackground(.hidden)
            .frame(minHeight: CGFloat(lines) * LineHeight.line23.rawValue)
            .padding(.vertical, 10)
            .padding(.horizontal, 14)
            .background(RoundedRectangle(cornerRadius: Radius.r10).fill(Palette.bg))
            .overlay(RoundedRectangle(cornerRadius: Radius.r10).strokeBorder(Palette.line))
    }
}
