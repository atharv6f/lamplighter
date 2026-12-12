// The view that draws a record's plain string: a name, a path, a host, a
// title, an id. It is one of the two views that may take a text's characters
// out. It draws them character for character, with each unseen character
// spelled out by the app's own table, and never formats them. It is not
// selectable, since it stands in rows and controls that a press must reach.

import Core
import Design
import SwiftUI

/// A record's plain string, in a role. An id, a value this app does not know
/// and a host are set in the mono typeface.
struct RecordTextView: View {
    let text: RecordText
    let role: TextRole

    /// The string in a role.
    init(_ text: RecordText, role: TextRole) {
        self.text = text
        self.role = role
    }

    var body: some View {
        Text(Self.drawn(text.drawnPieces)).role(text.look == .plain ? role : role.inMono)
    }

    /// A record's string as SwiftUI's text, for a line that sets it among
    /// the app's own words. Only its characters: the caller sets the look,
    /// mono included, which this view's own body takes from the text.
    static func drawn(_ text: RecordText) -> AttributedString {
        drawn(text.drawnPieces)
    }

    /// The pieces as SwiftUI's text: shown characters as they are, and each
    /// mark in the mark's look, which the role does not change.
    static func drawn(_ pieces: [TextPiece]) -> AttributedString {
        var drawn = AttributedString()
        for piece in pieces {
            switch piece {
            case .shown(let characters):
                drawn += AttributedString(characters)
            case .unseen(let name):
                drawn += marked("\u{2009}\(name)\u{2009}")
            case .outsideASCII(let characters):
                drawn += marked(characters)
            }
        }
        return drawn
    }

    private static func marked(_ characters: String) -> AttributedString {
        var mark = AttributedString(characters)
        mark[AttributeScopes.SwiftUIAttributes.FontAttribute.self] = TextMark.font
        mark[AttributeScopes.SwiftUIAttributes.ForegroundColorAttribute.self] = TextMark.ink
        mark[AttributeScopes.SwiftUIAttributes.BackgroundColorAttribute.self] = TextMark.fill
        return mark
    }
}
