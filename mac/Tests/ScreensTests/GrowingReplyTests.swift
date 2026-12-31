// A reply that grows is drawn in stretches, and the saved reply that takes its
// place as one. Both must be as tall, or the page would jump when the reply is
// done.

import AppKit
import LinkRecords
import SwiftUI
import Testing

@testable import Core
@testable import Screens

private let made = """
    Two made-up ways, and **one** is better.

    - tea
    - cake, with a line that is long enough to need a second row in a narrow column

    ## The first
    It costs less.

    10. ten
    11. eleven

    Some more words.

    1. one

    ```
    let tea = 1

    let cake = 2
    ```

    ### The second

    > said

    | What | Cost |
    | --- | --- |
    | Tea | 3 |

    # Last
    The end.
    """

@MainActor private func height(of view: some View) -> CGFloat {
    let host = NSHostingView(
        rootView: view.frame(width: 420).fixedSize(horizontal: false, vertical: true))
    host.layoutSubtreeIfNeeded()
    return host.fittingSize.height
}

@MainActor @Test func aGrowingReplyIsAsTallAsTheSavedOne() throws {
    var forms = GrowingForms()
    var end = made.startIndex
    while end < made.endIndex {
        end = made.index(end, offsetBy: 7, limitedBy: made.endIndex) ?? made.endIndex
        let text = MarkedText(
            text: String(made[..<end]), source: .model, unseen: [], cut: false)
        forms.take(text)
        let whole = try #require(formattedReply(text))
        #expect(
            height(of: GrowingReply(forms: forms))
                == height(of: FormattedReply(blocks: whole, roles: .chatReply)), "\(text.text)")
    }
    #expect(forms.settled.count > 3)
}
