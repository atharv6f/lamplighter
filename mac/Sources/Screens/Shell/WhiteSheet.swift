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
            .background(shape.fill(Palette.bg).dropShadow(.card))
            .overlay(shape.strokeBorder(Palette.line))
    }
}
