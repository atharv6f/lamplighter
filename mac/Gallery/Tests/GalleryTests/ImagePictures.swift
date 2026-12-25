// Pictures of images and files in a chat: beside a draft in each of its
// states, over a message, and while one is dragged above the page. A picture is taken in one
// go, so an image that is read first shows its empty frame; the drawn ones
// are made here.

import CoreGraphics
import Design
import Foundation
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

// The test library has an `Attachment` of its own.
private typealias Attachment = Core.Attachment

/// A client with no service behind it.
@MainActor private let client = LinkClient(
    store: Store(), transport: PipeTransport(listeningOn: []),
    clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)), log: LogList(),
    role: LinkRole(rawValue: "service"), appVersion: "0.0.1")

/// The files of a source that reads none.
@MainActor let noImages = ImageFiles(client: client)

private func image(_ id: String, _ width: Int, _ height: Int) -> MessageImage {
    MessageImage(
        blob: BlobRef(id: id, bytes: 1), mediaType: "image/png", width: width, height: height)
}

/// A made-up picture: a band of one colour over another.
private func madeUpPicture(_ width: Int, _ height: Int) -> CGImage {
    let canvas = CGContext(
        data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
        space: CGColorSpace(name: CGColorSpace.sRGB)!,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    canvas.setFillColor(CGColor(red: 0.85, green: 0.9, blue: 0.9, alpha: 1))
    canvas.fill(CGRect(x: 0, y: 0, width: width, height: height))
    canvas.setFillColor(CGColor(red: 0.2, green: 0.45, blue: 0.5, alpha: 1))
    canvas.fill(CGRect(x: 0, y: height * 3 / 4, width: width, height: height / 4))
    return canvas.makeImage()!
}

private func attachment(
    _ state: AttachmentState, name: String? = nil, kind: AttachmentKind = .image
) -> Attachment {
    Attachment(
        id: UUID().uuidString, name: name.map { RecordText($0) }, kind: kind, state: state)
}

private func paper(_ name: String, pages: Int, pictures: Int = 0) -> MessageFile {
    MessageFile(
        name: name, fileKind: .pdf, blob: BlobRef(id: name, bytes: 1), pages: pages,
        pictures: pictures)
}

private let notes = MessageFile(
    name: "notes.tex", fileKind: .text, blob: BlobRef(id: "notes", bytes: 1), pictures: 0)

@MainActor private func draft(_ attachments: [Attachment], note: AttachmentsNote? = nil)
    -> some View
{
    let added = Attachments(client: client, ids: CountingIds())
    added.putBack(attachments)
    return Composer(
        "Message", prompt: "Reply to Lamplighter", text: .constant("What is wrong here?"),
        onReturn: {},
        added: { AttachmentsView(attachments: added.all, files: noImages, remove: added.remove) },
        note: { if let note { AttachmentsNoteLine(note: note, changeModel: {}) } },
        controls: {
            IconButton(.plus, AttachmentWords.add) {}
            Button("Auto") {}.buttonStyle(.modeControl)
        },
        send: { SendButton(.send, "Send", tip: "Send the message") {} })
}

@Test @MainActor func theImagesBesideADraft() {
    let view = whitePage {
        draft([attachment(.image(image("b1", 1288, 812))), attachment(.adding)])
        draft(
            [attachment(.image(image("b1", 1288, 812))), attachment(.failed(nil))],
            note: .notAdded(.image, name: RecordText("scan-004.jpg"), why: nil))
        draft(
            [attachment(.image(image("b1", 1288, 812)))],
            note: .unseen(model: RecordText("Made-up 7B"), onThisMac: true, what: .images))
        draft([attachment(.image(image("b1", 1288, 812)))], note: .tooMany(.image))
        draft([]).overlay { DropHere() }.environment(\.fileIsOver, true)
    }
    expectPicture(of: view, named: "ImagesBesideADraft", in: "blocks")
}

@Test @MainActor func theFilesBesideADraft() {
    let plan = attachment(.file(paper("garden-plan.pdf", pages: 12)), kind: .file)
    let view = whitePage {
        draft([plan, attachment(.adding, name: "lamps.pdf", kind: .file)])
        draft([
            attachment(.image(image("b1", 1288, 812))), attachment(.file(notes), kind: .file),
            attachment(
                .file(paper("a-made-up-name-that-is-much-too-long-to-fit.pdf", pages: 1)),
                kind: .file),
        ])
        draft(
            [plan, attachment(.failed(nil), name: "old-photos.tar.gz", kind: .file)],
            note: .notAdded(.file, name: RecordText("old-photos.tar.gz"), why: nil))
        draft(
            [attachment(.file(paper("scan.pdf", pages: 3, pictures: 3)), kind: .file)],
            note: .unseen(model: RecordText("Made-up 7B"), onThisMac: true, what: .wholeFile))
    }
    expectPicture(of: view, named: "FilesBesideADraft", in: "blocks")
}

@Test @MainActor func theFilesOfAMessage() {
    let view = whitePage {
        MessageFiles(shown: [paper("garden-plan.pdf", pages: 12)], files: noImages)
        MessageFiles(
            shown: [
                paper("garden-plan.pdf", pages: 12), notes, paper("scan.pdf", pages: 3),
                paper("a-made-up-name-that-is-much-too-long-to-fit.pdf", pages: 1),
            ], files: noImages)
    }
    expectPicture(of: view, named: "FilesOfAMessage", in: "blocks")
}

@Test @MainActor func theImagesOfAMessage() {
    let wide = madeUpPicture(640, 400)
    let view = whitePage {
        ChatImageFace(drawn: .drawn(wide), fills: false).frame(width: 320, height: 200)
        HStack(spacing: Space.related) {
            ChatImageFace(drawn: .drawn(wide), fills: true).frame(width: 144, height: 144)
                .clipped()
            ChatImageFace(drawn: .failed, fills: true).frame(width: 144, height: 144)
        }
        MessageImages(
            images: [image("b1", 1288, 812), image("b2", 400, 900)],
            box: CGSize(width: 320, height: 240), side: .trailing, files: noImages)
        MessageImages(
            images: [image("b1", 1288, 812)], box: CGSize(width: 320, height: 240),
            files: noImages)
    }
    expectPicture(of: view, named: "ImagesOfAMessage", in: "blocks")
}

@Test @MainActor func anOpenImage() {
    let images = [image("b1", 1288, 812), image("b2", 400, 900)]
    let view = ImageViewer(
        opened: OpenedImages(images: images, index: 0), files: noImages, show: { _ in },
        close: {}
    )
    .frame(height: 560)
    expectPicture(of: view, named: "OpenImage", in: "blocks")
}
