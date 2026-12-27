// The images and files beside a draft: a row over the composer's field, each
// with a mark that takes it out, and the one line under the field when
// something needs the owner first.
//
// It reads which models see images only while there is something to send.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// What is beside a chat's draft, on a page with a source.
struct DraftAttachments: View {
    let added: Attachments?
    let context: ScreenContext

    var body: some View {
        if let added, !added.all.isEmpty {
            AttachmentsView(
                attachments: added.all, files: context.source.imageFiles, remove: added.remove
            )
            .holdingRead(Calls.modelList, ModelListParams(), in: context.source.loader)
        }
    }
}

extension ScreenContext {
    /// The line for what is beside a draft. `model` is the chat's own.
    @MainActor func attachmentsNote(
        _ added: Attachments?, model: String?, isPrivate: Bool
    ) -> AttachmentsNote? {
        added.flatMap {
            Core.attachmentsNote(
                $0, answering: source.modelsAnswering(own: model, isPrivate: isPrivate))
        }
    }

    /// Opens the settings' models. Nil when they can't be opened.
    @MainActor var openModels: (() -> Void)? {
        guard opens(.settings(.models)) else { return nil }
        return { navigation.open(.settings(.models)) }
    }
}

/// The row of images and files that go with a message.
struct AttachmentsView: View {
    let attachments: [Attachment]
    let files: ImageFiles
    /// The owner took one out.
    let remove: (Attachment.ID) -> Void
    @Environment(\.openedImages) private var openedImages

    var body: some View {
        FlowRow(spacing: Space.blocks) {
            ForEach(attachments) { attachment in
                tile(attachment)
                    .overlay(alignment: .topTrailing) {
                        RemoveMark { remove(attachment.id) }
                            .offset(x: Space.related, y: -Space.related)
                    }
            }
        }
        .padding(.top, Space.inControl)
        .padding(.leading, Space.inControl)
    }

    private static let side: CGFloat = 64

    @ViewBuilder private func tile(_ attachment: Attachment) -> some View {
        switch attachment.state {
        case .image(let image):
            ChatImage(
                image: image, fills: true, size: CGSize(width: Self.side, height: Self.side),
                radius: Radius.control, files: files, open: { open(attachment.id) })
        case .file(let file):
            FileCard(file: file, files: files)
        case .adding:
            blank(attachment, AttachmentWords.adding) { ProgressView().controlSize(.small) }
        case .failed:
            blank(attachment, AttachmentWords.notAdded(attachment.kind)) {
                IconView(.warning, size: .size16).foregroundStyle(Palette.amberInk)
            }
        }
    }

    /// One that is not ready: an image's empty square, or a file's name.
    @ViewBuilder private func blank(
        _ attachment: Attachment, _ words: AppWords, @ViewBuilder mark: () -> some View
    ) -> some View {
        switch attachment.kind {
        case .image:
            mark()
                .frame(width: Self.side, height: Self.side)
                .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
                .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.line))
                .accessibilityElement()
                .accessibilityLabel(Text(verbatim: words.text))
        case .file:
            FileCardFace(name: attachment.name, detail: words, mark: mark)
        }
    }

    private func open(_ id: Attachment.ID) {
        let ready = attachments.filter { $0.image != nil }
        guard let index = ready.firstIndex(where: { $0.id == id }) else { return }
        openedImages?.wrappedValue = OpenedImages(images: ready.compactMap(\.image), index: index)
    }
}

/// The small round mark that takes one out.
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
        .accessibilityLabel(Text(verbatim: AttachmentWords.remove.text))
        .help(Text(verbatim: AttachmentWords.remove.text))
    }
}

/// The line under the draft, with a thin line over it.
struct AttachmentsNoteLine: View {
    let note: AttachmentsNote
    /// Opens the models to pick another. Nil when they can't be opened.
    let changeModel: (() -> Void)?

    var body: some View {
        HStack(spacing: Space.related) {
            switch note {
            case .notAdded(let kind, let name, let why):
                IconView(.warning, size: .size14).foregroundStyle(Palette.amberInk)
                if let name {
                    RecordTextView(name, role: .detailValue).lineLimit(1).layoutPriority(-1)
                }
                if let why {
                    MarkedTextView(why, role: .notice, outsideLabel: ShellWords.fromOutside)
                } else {
                    Phrase(AttachmentWords.notAdded(kind), .notice)
                }
            case .unseen(let model, let onThisMac, let what):
                IconView(onThisMac ? .thisMac : .online, size: .size14)
                    .foregroundStyle(Palette.ink2)
                HStack(spacing: 0) {
                    RecordTextView(model, role: .notice)
                    Phrase(AttachmentWords.misses(what), .notice)
                }
                Spacer(minLength: Space.blocks)
                if let changeModel {
                    Button(AttachmentWords.changeModel.text, action: changeModel)
                        .buttonStyle(.canvas(.line, height: .small))
                }
            case .tooMany(let kind):
                Phrase(AttachmentWords.tooMany(kind), .notice)
            }
        }
        .noteUnderTheDraft()
    }
}

extension View {
    /// Sets a line under the draft, with a thin line over it.
    func noteUnderTheDraft() -> some View {
        frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, Space.blocks)
            .overlay(alignment: .top) { Rectangle().fill(Palette.line).frame(height: 1) }
            .padding(.leading, Space.inControl)
    }
}
