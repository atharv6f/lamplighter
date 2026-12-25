// In place of what an activity page could not read.

import Core
import Design
import SwiftUI

/// The words, and "Try again".
struct ActivityCouldNotRead: View {
    let tryAgain: @MainActor () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: Space.related) {
            Phrase(ReadWords.couldNotRead, .note)
            TextLink(ReadWords.tryAgain, icon: .tryAgain, action: tryAgain)
        }
    }
}
