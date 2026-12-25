// The images beside a draft: a row of small squares over the composer's
// field, each with a mark that takes it out, and the one line under the field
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
    let context: ScreenContext

    var body: some View {
        if let added, !added.images.isEmpty {
            AddedImagesView(
                images: added.images, files: context.source.imageFiles, remove: added.remove
            )
            .holdingRead(Calls.modelList, ModelListParams(), in: context.source.loader)
        }
    }
}

extension ScreenContext {
    /// The line for the images beside a draft. `model` is the chat's own.
    @MainActor func imagesNote(
        _ added: AddedImages?, model: String?, isPrivate: Bool
    ) -> ImagesNote? {
        added.flatMap {
            Core.imagesNote($0, answering: source.modelsAnswering(own: model, isPrivate: isPrivate))
        }
    }

    /// Opens the settings' models. Nil when they can't be opened.
    @MainActor var openModels: (() -> Void)? {
        guard opens(.settings(.models)) else { return nil }
        return { navigation.open(.settings(.models)) }
    }
}

/// The row of images that go with a message.
struct AddedImagesView: View {
    let images: [AddedImage]
    let files: ImageFiles
    /// The owner took one out.
    let remove: (AddedImage.ID) -> Void
    @Environment(\.openedImages) private var openedImages

    var body: some View {
        FlowRow(spacing: Space.blocks) {
            ForEach(images) { tile($0) }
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
                    IconView(.warning, size: .size16).foregroundStyle(Palette.amberInk)
                }
            }
        }
        .overlay(alignment: .topTrailing) {
            RemoveMark { remove(tile.id) }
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
        let ready = images.filter { $0.image != nil }
        guard let index = ready.firstIndex(where: { $0.id == id }) else { return }
        openedImages?.wrappedValue = OpenedImages(images: ready.compactMap(\.image), index: index)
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

/// The line under the draft, with a thin line over it.
struct ImagesNoteLine: View {
    let note: ImagesNote
    /// Opens the models to pick another. Nil when they can't be opened.
    let changeModel: (() -> Void)?

    var body: some View {
        HStack(spacing: Space.related) {
            switch note {
            case .notAdded(let name, let why):
                IconView(.warning, size: .size14).foregroundStyle(Palette.amberInk)
                if let name {
                    RecordTextView(name, role: .detailValue).lineLimit(1).layoutPriority(-1)
                }
                if let why {
                    MarkedTextView(why, role: .notice, outsideLabel: ShellWords.fromOutside)
                } else {
                    Phrase(ImageWords.notAdded, .notice)
                }
            case .unseen(let model, let onThisMac):
                IconView(onThisMac ? .thisMac : .online, size: .size14)
                    .foregroundStyle(Palette.ink2)
                HStack(spacing: 0) {
                    RecordTextView(model, role: .notice)
                    Phrase(ImageWords.cannotSee, .notice)
                }
                Spacer(minLength: Space.blocks)
                if let changeModel {
                    Button(ImageWords.changeModel.text, action: changeModel)
                        .buttonStyle(.canvas(.line, height: .small))
                }
            case .tooMany:
                Phrase(ImageWords.tooMany, .notice)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.top, Space.blocks)
        .overlay(alignment: .top) { Rectangle().fill(Palette.line).frame(height: 1) }
        .padding(.leading, Space.inControl)
    }
}
