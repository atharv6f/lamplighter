// Pictures of images in a chat: beside a draft in each of its states, over a
// message, and while one is dragged above the page. A picture is taken in one
// go, so an image that is read first shows its empty frame; the drawn ones
// are made here.

import CoreGraphics
import Design
import LinkRecords
import SwiftUI
import TestKit
import Testing

@testable import Core
@testable import Screens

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

@MainActor private func draft(_ states: [AddedImageState], note: ImagesNote? = nil) -> some View {
    let added = AddedImages(client: client, ids: CountingIds())
    added.putBack(
        states.enumerated().map { AddedImage(id: "\($0.offset)", name: nil, state: $0.element) })
    return Composer(
        "Message", prompt: "Reply to Lamplighter", text: .constant("What is wrong here?"),
        onReturn: {},
        added: { AddedImagesView(images: added.images, files: noImages, remove: added.remove) },
        note: { if let note { ImagesNoteLine(note: note, changeModel: {}) } },
        controls: {
            IconButton(.plus, ImageWords.add) {}
            Button("Auto") {}.buttonStyle(.modeControl)
        },
        send: { SendButton(.send, "Send", tip: "Send the message") {} })
}

@Test @MainActor func theImagesBesideADraft() {
    let view = whitePage {
        draft([.ready(image("b1", 1288, 812)), .adding])
        draft(
            [.ready(image("b1", 1288, 812)), .failed(nil)],
            note: .notAdded(name: RecordText("scan-004.jpg"), why: nil))
        draft(
            [.ready(image("b1", 1288, 812))],
            note: .unseen(model: RecordText("Made-up 7B"), onThisMac: true))
        draft([.ready(image("b1", 1288, 812))], note: .tooMany)
        draft([]).overlay { DropHere() }.environment(\.imageIsOver, true)
    }
    expectPicture(of: view, named: "ImagesBesideADraft", in: "blocks")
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
