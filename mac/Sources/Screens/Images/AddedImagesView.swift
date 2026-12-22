// The images beside a draft: a row of small squares over the composer's
// field, each with a mark that takes it out, and the one line under them
// when something needs the owner first.
//
// It reads which models see images only while there is an image to send.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The images beside a chat's draft, on a page with a source.
struct DraftImages: View {
    let added: AddedImages?
    let note: ImagesNote?
    let context: ScreenContext

    var body: some View {
        if let added, !added.images.isEmpty {
            AddedImagesView(
                added: added, note: note, files: context.source.imageFiles,
                changeModel: changeModel
            )
            .holdingRead(Calls.modelList, ModelListParams(), in: context.source.loader)
        }
    }

    private var changeModel: (() -> Void)? {
        guard context.opens(.settings(.models)) else { return nil }
        return { context.navigation.open(.settings(.models)) }
    }
}

extension ScreenContext {
    /// The line for a draft's images, from the models the settings hold.
    @MainActor func imagesNote(_ added: AddedImages?, isPrivate: Bool) -> ImagesNote? {
        guard let added else { return nil }
        let models: [Model]? =
            if case .loaded(let answer) = source.loader.state(Calls.modelList, ModelListParams()) {
                answer.models
            } else { nil }
        return Core.imagesNote(added, models: models, isPrivate: isPrivate)
    }
}

/// The row of images, and the line under it.
struct AddedImagesView: View {
    let added: AddedImages
    let note: ImagesNote?
    let files: ImageFiles
    /// Opens the settings' models. Nil when they can't be opened.
    var changeModel: (() -> Void)?
    @Environment(\.openImages) private var openImages

    var body: some View {
        VStack(alignment: .leading, spacing: Space.blocks) {
            FlowRow(spacing: Space.blocks) {
                ForEach(added.images) { tile($0) }
            }
            if let note {
                ImagesNoteLine(note: note, changeModel: changeModel)
            }
        }
        .padding(.top, Space.inControl)
        .padding(.leading, Space.inControl)
    }

    private static let side: CGFloat = 64

    private func tile(_ tile: AddedImage) -> some View {
        Group {
            switch tile.state {
            case .ready(let image):
                ChatImage(
                    image: image, fills: true, size: CGSize(width: Self.side, height: Self.side),
                    radius: Radius.control, files: files,
                    open: { open(tile.id) })
            case .adding:
                blank(ImageWords.adding) { ProgressView().controlSize(.small) }
            case .failed:
                blank(ImageWords.notAdded) {
                    IconView(.warning, size: .size16).foregroundStyle(Palette.ink3)
                }
            }
        }
        .overlay(alignment: .topTrailing) {
            RemoveMark { added.remove(tile.id) }
                .offset(x: Space.related, y: -Space.related)
        }
    }

    private func blank(_ words: AppWords, @ViewBuilder mark: () -> some View) -> some View {
        mark()
            .frame(width: Self.side, height: Self.side)
            .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
            .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.line))
            .accessibilityElement()
            .accessibilityLabel(Text(verbatim: words.text))
    }

    private func open(_ id: AddedImage.ID) {
        let ready = added.images.filter { $0.image != nil }
        guard let index = ready.firstIndex(where: { $0.id == id }) else { return }
        openImages(OpenedImages(images: ready.compactMap(\.image), index: index))
    }
}

/// The small round mark that takes an image out.
private struct RemoveMark: View {
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            IconView(.close, size: .size12)
                .foregroundStyle(Palette.white)
                .scaleEffect(0.7)
                .frame(width: 20, height: 20)
                .background(Circle().fill(Palette.ink))
                .overlay(Circle().strokeBorder(Palette.bg, lineWidth: 2).padding(-2))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(verbatim: ImageWords.remove.text))
        .help(Text(verbatim: ImageWords.remove.text))
    }
}

/// The line under a draft's images.
private struct ImagesNoteLine: View {
    let note: ImagesNote
    let changeModel: (() -> Void)?

    var body: some View {
        HStack(spacing: Space.related) {
            switch note {
            case .notAdded(let why):
                IconView(.warning, size: .size14).foregroundStyle(Palette.ink3)
                if let why {
                    MarkedTextView(why, role: .note, outsideLabel: ShellWords.fromOutside)
                } else {
                    Phrase(ImageWords.notAdded, .note)
                }
            case .unseen(let model):
                IconView(.warning, size: .size14).foregroundStyle(Palette.ink3)
                HStack(spacing: 0) {
                    RecordTextView(model, role: .note)
                    Phrase(ImageWords.cannotSee, .note)
                }
                if let changeModel {
                    TextLink(ImageWords.changeModel, action: changeModel)
                }
            case .tooMany:
                Phrase(ImageWords.tooMany, .note)
            }
        }
    }
}
