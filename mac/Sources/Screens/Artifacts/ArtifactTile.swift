// An artifact's card on the page of all artifacts: its picture on a quiet
// ground, its title, and where it comes from. A press opens it, and its menu
// holds Delete.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// An artifact's card on the page of all artifacts.
struct ArtifactTile: View {
    let row: ArtifactCardRow
    let page: AllArtifacts
    let context: ScreenContext

    var body: some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            card
            if let earlier = row.earlier {
                TextLink(earlier.words) { page.turn(earlier.made) }
            }
        }
    }

    @ViewBuilder private var card: some View {
        if context.canDelete(by: Calls.artifactDelete) {
            button.rowMenu(DeletingWords.more, at: .topTrailing, inset: Space.related) {
                DeleteEntry { context.askToDelete(artifact: row.artifact) }
            }
        } else {
            button
        }
    }

    private var button: some View {
        Button {
            context.navigation.open(row.opens)
        } label: {
            VStack(alignment: .leading, spacing: Space.inControl) {
                ArtifactPicture(of: row.artifact.id, height: 196, context: context)
                    .padding(.bottom, Space.related)
                RecordTextView(RecordText(row.artifact.title), role: .tileTitle).lineLimit(1)
                Phrase(row.from, .tileFrom)
                if let line = row.line {
                    MarkedTextView(
                        inRow: line, role: .tileFrom, outsideLabel: ShellWords.fromOutside
                    )
                    .lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.card)))
        .disabled(!context.opens(row.opens))
    }
}

extension TextRole {
    /// An artifact's title under its picture. It is cut at the card's width,
    /// which a role that keeps to one line by itself would not be.
    fileprivate static let tileTitle = TextRole(.title, Palette.ink)
    /// Where it comes from, under its title.
    fileprivate static let tileFrom = TextRole(.body, Palette.ink3)
}
