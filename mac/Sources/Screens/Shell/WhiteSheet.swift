// The white sheet a page lays its content on: a job's result, a list of what
// needs the owner.

import Design
import SwiftUI

extension View {
    /// Lays the content on a white sheet across the page.
    func onWhiteSheet(padding: CGFloat = Space.parts) -> some View {
        let shape = RoundedRectangle(cornerRadius: Radius.large)
        return self.padding(padding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(shape.fill(Palette.sheet).dropShadow(.card))
            .overlay(shape.strokeBorder(Palette.line))
    }

    /// Lays rows on a white sheet. Each row brings room of its own above and
    /// below, so the sheet adds less there than at the sides, and the first
    /// row stands as far from the top as from the side.
    func rowsOnWhiteSheet() -> some View {
        padding(.horizontal, Space.inCard).onWhiteSheet(padding: Space.related)
    }
}
