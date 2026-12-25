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
                IconView(failed ? .warning : .page, size: .size18)
                    .foregroundStyle(failed ? Palette.amberInk : Palette.ink2)
            }
        }
        .buttonStyle(.plain)
        .quickLookPreview($copy)
        .onChange(of: copy) { closed, _ in
            if let closed { removeCopy(closed) }
        }
    }

    private func open() async {
        guard copy == nil else { return }
        let data = await files.data(of: file)
        copy = data.flatMap { savedCopy(of: file, $0) }
        failed = copy == nil
    }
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

/// Saves the file in a new folder of its own, which only this Mac's owner can
/// read. Nil when the disk does not take it.
func savedCopy(of file: MessageFile, _ data: Data) -> URL? {
    let folder = FileManager.default.temporaryDirectory
        .appending(path: "file-\(UUID().uuidString)", directoryHint: .isDirectory)
    let copy = folder.appending(path: copyName(of: file), directoryHint: .notDirectory)
    do {
        try FileManager.default.createDirectory(
            at: folder, withIntermediateDirectories: false,
            attributes: [.posixPermissions: 0o700])
        try data.write(to: copy)
        return copy
    } catch {
        return nil
    }
}

/// Removes a saved copy with its folder.
func removeCopy(_ copy: URL) {
    try? FileManager.default.removeItem(at: copy.deletingLastPathComponent())
}

/// The copy's name. Its ending says how the preview draws it, so it goes by
/// what the service read and not by the name: a web page is shown as the text
/// it is, and never runs.
func copyName(of file: MessageFile) -> String {
    let ending = file.fileKind == .pdf ? ".pdf" : ".txt"
    let name = file.name.replacing("/", with: "-")
    return name.lowercased().hasSuffix(ending) ? name : name + ending
}
