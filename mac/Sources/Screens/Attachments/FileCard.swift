// A file of a message: its name and what it is, beside a draft and in the
// chat. A press opens it in the Mac's own preview, from a copy that goes when
// the preview closes.

import Core
import Design
import Foundation
import LinkRecords
import QuickLook
import SwiftUI
import Words

/// A file that can be pressed to open it.
struct FileCard: View {
    let file: MessageFile
    let files: ImageFiles
    /// Nil where nothing can be opened, as in a saved picture.
    @Environment(\.filePreviews) private var previews
    @State private var copy: URL?
    @State private var failed = false

    var body: some View {
        Button {
            Task { await open() }
        } label: {
            FileCardFace(
                name: RecordText(file.name),
                detail: failed ? AttachmentWords.notRead : AttachmentWords.kind(of: file)
            ) {
                IconView(failed ? .warning : mark, size: .size18)
                    .foregroundStyle(failed ? Palette.amberInk : Palette.ink2)
            }
        }
        .buttonStyle(.plain)
        .quickLookPreview($copy)
        .onChange(of: copy) { closed, _ in remove(closed) }
        .onDisappear { remove(copy) }
    }

    private var mark: Icon { file.fileKind == .workbook ? .table : .page }

    private func open() async {
        guard copy == nil, let previews else { return }
        let data = await files.data(of: file)
        let path = if let data { await previews.saved(data, of: file) } else { String?.none }
        copy = path.map { URL(fileURLWithPath: $0) }
        failed = copy == nil
    }

    private func remove(_ closed: URL?) {
        guard let closed, let previews else { return }
        Task { await previews.closed(closed.path) }
    }
}

extension EnvironmentValues {
    /// What makes the copies the Mac's preview opens, or nil where no file
    /// opens.
    @Entry var filePreviews: FilePreviews? = nil
}

/// What a card shows: a mark, and beside it the name over what the file is.
struct FileCardFace<Mark: View>: View {
    let name: RecordText?
    let detail: AppWords
    @ViewBuilder let mark: Mark

    /// As high as an image beside a draft, so the two stand in one row.
    static var height: CGFloat { 64 }

    var body: some View {
        HStack(spacing: Space.related) {
            mark.frame(width: Space.parts, height: Space.parts)
            VStack(alignment: .leading, spacing: 0) {
                if let name {
                    RecordTextView(name, role: .itemTitle).lineLimit(1).truncationMode(.middle)
                }
                Phrase(detail, .itemDetail)
            }
        }
        .padding(.leading, Space.related)
        .padding(.trailing, Space.inCard)
        .frame(maxWidth: 280, alignment: .leading)
        .fixedSize(horizontal: true, vertical: false)
        .frame(height: Self.height)
        .background(RoundedRectangle(cornerRadius: Radius.control).fill(Palette.fill))
        .overlay(RoundedRectangle(cornerRadius: Radius.control).strokeBorder(Palette.line))
        .contentShape(RoundedRectangle(cornerRadius: Radius.control))
        .accessibilityElement(children: .combine)
    }
}

/// The files of a message in the chat, at the end of the line as its words are.
struct MessageFiles: View {
    let shown: [MessageFile]
    let files: ImageFiles

    var body: some View {
        FlowRow(spacing: Space.related, packedTo: .trailing) {
            ForEach(Array(shown.enumerated()), id: \.offset) { FileCard(file: $1, files: files) }
        }
    }
}
