// The page "Words the app uses": each everyday word beside the one term the
// code uses for it, and where the term shows.

import Core
import Design
import SwiftUI
import Words

/// Words the app uses.
struct WordsPage: View {
    let context: ScreenContext

    var body: some View {
        PlacePage(
            DeveloperWords.Words.title, width: .wide,
            back: { DeveloperBack(navigation: context.navigation) },
            lead: { Phrase(DeveloperWords.Words.lead, .lead) }
        ) {
            RowList {
                ForEach(wordsPagePairs, id: \.term) { pair in
                    HStack(alignment: .top, spacing: Space.cards) {
                        Phrase(pair.everyday, .itemTitle).frame(width: 192, alignment: .leading)
                        Phrase(pair.term, .exact).frame(width: 112, alignment: .leading)
                        Phrase(pair.note, .note).frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
            Phrase(DeveloperWords.Words.foot, .note)
        }
    }
}
