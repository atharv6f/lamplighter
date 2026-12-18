// A row of a list: a title, perhaps a line under it, perhaps a mark at its
// left and something at its right. Most pages outside the chat are lists of
// these. The title and the line under it are views, so a screen can hand in a
// record's text as well as words the app wrote.

import SwiftUI

/// One row of a list.
public struct ListRow<Title: View, Detail: View, Mark: View, Trailing: View>: View {
    let title: Title
    let detail: Detail
    let mark: Mark
    let trailing: Trailing

    /// A row. Each part but the title may be left out.
    public init(
        @ViewBuilder title: () -> Title,
        @ViewBuilder detail: () -> Detail = { EmptyView() },
        @ViewBuilder mark: () -> Mark = { EmptyView() },
        @ViewBuilder trailing: () -> Trailing = { EmptyView() }
    ) {
        self.title = title()
        self.detail = detail()
        self.mark = mark()
        self.trailing = trailing()
    }

    /// The canvas puts a row with a line under its title at the top, and a
    /// row of one line in the middle.
    private var hasDetail: Bool { Detail.self != EmptyView.self }

    /// The row.
    public var body: some View {
        HStack(alignment: hasDetail ? .top : .center, spacing: Space.inCard) {
            if Mark.self != EmptyView.self {
                // The mark sits on the title's first line.
                mark.padding(.top, hasDetail ? Space.related : 0)
            }
            VStack(alignment: .leading, spacing: Space.inControl) {
                title.role(.itemTitle)
                detail.role(.itemDetail)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            trailing
        }
    }
}
