// A picture of an artifact on a quiet ground: on its card on the page of all
// artifacts, and on the card of the job that keeps it up to date.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI

/// The start of an artifact as it looks, on a quiet ground. Its room is there
/// before the picture is, and stays when none could be taken. Nothing is drawn of
/// one that was deleted.
struct ArtifactPicture: View {
    /// What the picture is taken of. It is taken again when this moves.
    private struct Subject: Equatable {
        let shown: ShownArtifact
        /// A page's rows are in another artifact, so any change of one counts.
        let mark: String
    }

    private let height: CGFloat
    private let context: ScreenContext
    @State private var open: OpenArtifact
    @State private var picture: NSImage?

    /// Wider than this the picture would be blurred.
    private static let mostWidth: CGFloat = 400

    init(of artifact: ArtifactId, height: CGFloat, context: ScreenContext) {
        self.height = height
        self.context = context
        _open = State(initialValue: OpenArtifact(artifact, loader: context.source.loader))
    }

    var body: some View {
        // A stack holds the read, also while nothing is drawn.
        VStack(spacing: 0) {
            if open.state != .gone { ground }
        }
        .accessibilityHidden(true)
        .holdingRead(Calls.artifactGet, open.read, in: context.source.loader)
        .task(id: open.moment) { await open.follow() }
        .task(id: subject) { await takePicture() }
    }

    private var ground: some View {
        RoundedRectangle(cornerRadius: Radius.card).fill(Palette.fill)
            .frame(height: height)
            .overlay(alignment: .top) {
                if let picture {
                    Image(nsImage: picture).resizable().scaledToFit()
                        .clipShape(RoundedRectangle(cornerRadius: Radius.small))
                        .dropShadow(.card)
                        .frame(maxWidth: Self.mostWidth)
                        // As high as it is at this width: the rest is cut off.
                        .fixedSize(horizontal: false, vertical: true)
                        .padding([.top, .horizontal], Space.inCard)
                }
            }
            .clipShape(RoundedRectangle(cornerRadius: Radius.card))
    }

    private var subject: Subject? {
        guard case .shown(let shown) = open.state else { return nil }
        let mark =
            shown.artifact.type == .page ? context.source.store.toldMarks["artifacts"] : nil
        return Subject(shown: shown, mark: mark?.rawValue ?? "")
    }

    private func takePicture() async {
        guard let subject, let html = await ArtifactPages.still(of: subject.shown) else { return }
        let type = subject.shown.artifact.type
        let size = PictureSize.inList(type)
        let taken =
            if type == .page {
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
