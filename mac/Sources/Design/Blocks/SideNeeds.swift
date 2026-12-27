// What needs the owner, at the top of the side menu: the heading, and a row
// for each chat, job or account that waits, with what it needs under its name.

import SwiftUI
import Words

/// The group: its heading over its rows.
public struct SideNeeds<Rows: View>: View {
    let heading: AppWords
    let rows: Rows

    /// The group, with its rows handed in.
    public init(_ heading: AppWords, @ViewBuilder rows: () -> Rows) {
        self.heading = heading
        self.rows = rows()
    }

    /// The heading, then the rows.
    public var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            Phrase(heading, .needsYou)
                .padding(.horizontal, Space.blocks)
                .padding(.bottom, Space.inControl)
            rows
        }
    }
}

/// The room the dot of a row stands in, as wide as the icon of a place.
private let markWidth: CGFloat = 16

/// How far in the words of a row begin, for what stands under the rows.
public let sideNeedWordsInset = Space.blocks + markWidth + Space.blocks

/// One row of the group. Its name and what it needs are records' words, or
/// the app's, so the screen hands both in as views.
public struct SideNeedItem<Name: View, Need: View>: View {
    let isHere: Bool
    let live: Bool
    let action: () -> Void
    let name: Name
    let need: Need

    /// The row: whether its page is open, whether what it says is now or was
    /// saved when the service stopped, what pressing it does, its name, and
    /// what it needs.
    public init(
        isHere: Bool, live: Bool, action: @escaping () -> Void,
        @ViewBuilder name: () -> Name, @ViewBuilder need: () -> Need
    ) {
        self.isHere = isHere
        self.live = live
        self.action = action
        self.name = name()
        self.need = need()
    }

    /// The dot, then the name over what it needs. A long need takes two lines:
    /// what is asked is the reason to open it.
    public var body: some View {
        Button(action: action) {
            HStack(alignment: .top, spacing: Space.blocks) {
                Dot(live ? .needs : .idle)
                    .frame(width: markWidth, height: TextStyle.body.lineHeight)
                VStack(alignment: .leading, spacing: 0) {
                    name.lineLimit(1)
                    need.lineLimit(2)
                }
                .truncationMode(.tail)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .background(
                RoundedRectangle(cornerRadius: Radius.control)
                    .fill(isHere ? Palette.picked : .clear)
            )
            .contentShape(RoundedRectangle(cornerRadius: Radius.control))
        }
        .buttonStyle(.press(.card(radius: Radius.control)))
        .tellsTheSideMenuOfTheKeyboard()
    }
}
