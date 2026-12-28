// An artifact's card on the page of all artifacts: its picture on a quiet
// ground, its title, and where it comes from. A press opens it, and its menu
// holds Delete.

import AppKit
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
                TilePicture(artifact: row.artifact, context: context)
                    .padding(.bottom, Space.related)
                RecordTextView(RecordText(row.artifact.title), role: .tileTitle)
                Phrase(row.from, .tileFrom)
                if let line = row.line {
                    MarkedTextView(
                        inRow: line, role: .tileFrom, outsideLabel: ShellWords.fromOutside)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.card(radius: Radius.card)))
        .disabled(!context.opens(row.opens))
    }
}

/// The start of an artifact as it looks, on a quiet ground. Its room is there
/// before the picture is, and stays when none could be taken.
private struct TilePicture: View {
    /// What the picture is taken of. It is taken again when this moves.
    private struct Subject: Equatable {
        let shown: ShownArtifact
        /// A page's rows are in another artifact, so any change of one counts.
        let mark: String
    }

    let artifact: Artifact
    let context: ScreenContext
    @State private var open: OpenArtifact
    @State private var picture: NSImage?

    private static let height: CGFloat = 196

    init(artifact: Artifact, context: ScreenContext) {
        self.artifact = artifact
        self.context = context
        _open = State(initialValue: OpenArtifact(artifact.id, loader: context.source.loader))
    }

    var body: some View {
        RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill)
            .frame(height: Self.height)
            .overlay(alignment: .top) {
                if let picture {
                    Image(nsImage: picture).resizable().scaledToFit()
                        .clipShape(RoundedRectangle(cornerRadius: Radius.small))
                        .dropShadow(.card)
                        .padding([.top, .horizontal], Space.inCard)
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: Radius.card))
            .accessibilityHidden(true)
            .holdingRead(Calls.artifactGet, open.read, in: context.source.loader)
            .task(id: open.moment) { await open.follow() }
            .task(id: subject) { await takePicture() }
    }

    private var subject: Subject? {
        guard case .shown(let shown) = open.state else { return nil }
        let mark = artifact.type == .page ? context.source.store.toldMarks["artifacts"] : nil
        return Subject(shown: shown, mark: mark?.rawValue ?? "")
    }

    private func takePicture() async {
        guard let subject, let html = await ArtifactPages.still(of: subject.shown) else { return }
        let size = PictureSize.inList(artifact.type)
        let taken =
            if artifact.type == .page {
                await PagePictures.shared.picture(
                    ofRunning: html, subject.shown, size, mark: subject.mark,
                    loader: context.source.loader)
            } else {
                await PagePictures.shared.picture(
                    of: PageFonts.added(to: html, look: subject.shown.look), size)
            }
        // The picture of before stays until there is a newer one.
        if !Task.isCancelled, let taken { picture = taken }
    }
}

extension TextRole {
    /// An artifact's title under its picture.
    fileprivate static let tileTitle = TextRole(.title, Palette.ink, oneLine: true)
    /// Where it comes from, under its title.
    fileprivate static let tileFrom = TextRole(.body, Palette.ink3, oneLine: true)
}
