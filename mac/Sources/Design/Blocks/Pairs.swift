// A name and its value side by side, the name in a column of its own width.
// Pages outside the chat use the larger pair; a chat's details use the
// smaller one. The value is a view, so it can be a record's text.

import SwiftUI
import Words

/// A name and its value, on a page outside the chat.
public struct NameValue<Value: View>: View {
    let name: AppWords
    let nameWidth: CGFloat
    let value: Value

    /// The pair, the name in a column 110 points wide unless told.
    public init(_ name: AppWords, nameWidth: CGFloat = 110, @ViewBuilder value: () -> Value) {
        self.name = name
        self.nameWidth = nameWidth
        self.value = value()
    }

    /// The pair.
    public var body: some View {
        HStack(alignment: .top, spacing: Space.inCard) {
            Phrase(name, .pairName).frame(width: nameWidth, alignment: .leading)
            value.role(.pairValue).frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// A name and its value in a chat's details, a step smaller.
public struct DetailPair<Value: View>: View {
    let name: AppWords
    let value: Value

    /// The pair, the name in a column 96 points wide.
    public init(_ name: AppWords, @ViewBuilder value: () -> Value) {
        self.name = name
        self.value = value()
    }

    /// The pair.
    public var body: some View {
        HStack(alignment: .top, spacing: Space.blocks) {
            Phrase(name, .detailName).frame(width: 96, alignment: .leading)
            value.role(.detailValue).frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}
