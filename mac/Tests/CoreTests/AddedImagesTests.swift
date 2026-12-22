// The images beside a draft: each goes to the service in pieces as soon as it
// is added, waits there under its id, and goes with the message by that id.
// One that does not come through holds the message, and the line under the
// images says why.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let withImages = ["link", "sessions", "run_record", "images"]

func madeUpImage(_ id: String, bytes: Int = 3) -> MessageImage {
    MessageImage(
        blob: BlobRef(id: id, bytes: bytes), mediaType: "image/png", width: 40, height: 30)
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func file(_ name: String?, bytes: Int = 3) -> ImageFile {
    ImageFile(name: name, data: Data(repeating: 7, count: bytes))
}

/// Answers the next piece as the last of its image.
private func openNext(_ farEnd: PipeFarEnd, as id: String) async {
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("image.add"))
    guard case .int(let size) = params(line)["size"] else { return }
    await farEnd.write(
        resultLine(
            callNumber(line),
            ImageAddReturns(received: size, image: madeUpImage(id), atPos: 1)))
}

/// Adds one image, and lets the service open it under this id.
@MainActor private func add(_ id: String, to images: AddedImages, over farEnd: PipeFarEnd) async {
    async let adding: Void = images.add([file("\(id).png")])
    await openNext(farEnd, as: id)
    await adding
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageGoesInPiecesUnderOneIdAndIsReady() async {
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let images = rig.runner.addedImages()
    #expect(images.offered)
    let size = Limits.imagePieceBytes + 5
    async let adding: Void = images.add([file("lamp.png", bytes: size)])
    let first = params(await answerPiece(farEnd, received: Limits.imagePieceBytes))
    #expect(images.images.map(\.state) == [.adding])
    #expect(!images.allReady)
    let second = params(await answerPiece(farEnd, received: size, image: madeUpImage("b1")))
    await adding
    #expect(first["upload"] == second["upload"])
    #expect(first["offset"] == .int(0))
    #expect(second["offset"] == .int(Limits.imagePieceBytes))
    #expect(second["size"] == .int(size))
    #expect(second["base64"] == .string(Data(repeating: 7, count: 5).base64EncodedString()))
    #expect(images.images.map(\.state) == [.ready(madeUpImage("b1"))])
    #expect(images.allReady)
}

@discardableResult
private func answerPiece(
    _ farEnd: PipeFarEnd, received: Int, image: MessageImage? = nil
) async -> [String: Json] {
    let line = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(line), ImageAddReturns(received: received, image: image, atPos: 1)))
    return line
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageTakenOutIsSentNoFurther() async {
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let images = rig.runner.addedImages()
    async let adding: Void = images.add([file(nil, bytes: Limits.imagePieceBytes * 3)])
    let line = await sentCall(farEnd)
    images.remove(images.images[0].id)
    await farEnd.write(
        resultLine(
            callNumber(line), ImageAddReturns(received: Limits.imagePieceBytes, atPos: 1)))
    await adding
    #expect(images.images.isEmpty)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatGetsNoFurtherEndsTheImage() async {
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let images = rig.runner.addedImages()
    async let adding: Void = images.add([file(nil, bytes: Limits.imagePieceBytes * 2)])
    await answerPiece(farEnd, received: 0)
    await adding
    #expect(images.images.map(\.state) == [.failed(nil)])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageTheServiceCantOpenSaysWhyAndHoldsTheMessage()
    async
{
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let images = rig.runner.addedImages()
    async let adding: Void = images.add([file("notes.png")])
    let line = await sentCall(farEnd)
    let refusal = madeUpRefusal("bad_request", kind: .invalidInput)
    await farEnd.write(refusalLine(callNumber(line), refusal))
    await adding
    #expect(!images.allReady)
    let note = imagesNote(images, answering: [])
    #expect(note == .notAdded(name: RecordText("notes.png"), why: refusal.message))
    #expect(note?.holdsMessage == true)
    images.remove(images.images[0].id)
    #expect(images.allReady)
    #expect(imagesNote(images, answering: []) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyAsManyAsAMessageHoldsAreTaken() async {
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let images = rig.runner.addedImages()
    let files = (0...Limits.messageImages).map { file("\($0).png") }
    async let adding: Void = images.add(files)
    for number in 0..<Limits.messageImages { await openNext(farEnd, as: "b\(number)") }
    await adding
    #expect(images.images.count == Limits.messageImages)
    let note = imagesNote(images, answering: [])
    #expect(note == .tooMany)
    #expect(note?.holdsMessage == false)
    images.remove(images.images[0].id)
    #expect(!images.someLeftOut)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theNoteNamesAModelThatCantSee() async {
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let images = rig.runner.addedImages()
    let blind = seeing("made-up-local", here: true, sees: false)
    let sighted = seeing("made-up-paid", here: false, sees: true)
    #expect(imagesNote(images, answering: [blind]) == nil)
    await add("b1", to: images, over: farEnd)
    #expect(imagesNote(images, answering: []) == nil)
    // The service gives the message to the one behind it, which sees.
    #expect(imagesNote(images, answering: [blind, sighted]) == nil)
    #expect(
        imagesNote(images, answering: [blind])
            == .unseen(model: RecordText("made-up-local"), onThisMac: true))
    // An older service says nothing of it.
    #expect(imagesNote(images, answering: [seeing("made-up-local", here: true, sees: nil)]) == nil)
}

/// A made-up model that sees images, or not.
private func seeing(_ name: String, here: Bool, sees: Bool?) -> Model {
    Model(name: name, onThisMac: here, priced: !here, images: sees)
}

@Test func theModelsAnsweringAreTheChatsOwnOrTheMainOneThenTheBackup() {
    let models = ModelsMadeUp.models(
        [ModelsMadeUp.local, ModelsMadeUp.paid, ModelsMadeUp.other],
        main: "paid", backup: "other", forPrivate: "local")
    func names(_ own: String?, isPrivate: Bool) -> [String] {
        let chat = MadeUp.session(
            "sess-a", with: ["private": .bool(isPrivate), "model": own.map(Json.string) ?? .null])
        return modelsAnswering(chat, isPrivate: isPrivate, models).map(\.name)
    }
    #expect(modelsAnswering(nil, isPrivate: false, models).map(\.name) == ["paid", "other"])
    #expect(names(nil, isPrivate: false) == ["paid", "other"])
    #expect(names("local", isPrivate: false) == ["local", "other"])
    #expect(names("gone", isPrivate: false) == ["paid", "other"])
    #expect(names(nil, isPrivate: true) == ["local"])
    // A private chat takes its own model, and the backup behind it, only when
    // they are on this Mac.
    #expect(names("other", isPrivate: true) == ["other"])
    #expect(names("paid", isPrivate: true) == ["local"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatTakesNoImagesOffersNone() async {
    let rig = ActRig()
    _ = await rig.link.connect()
    #expect(!rig.runner.addedImages().offered)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewChatStartsWithItsImagesAndNoWords() async {
    let rig = ActRig(capabilities: withImages)
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    #expect(!start.hasMessage)
    guard let images = start.images else {
        Issue.record("a start that can send takes images")
        return
    }
    async let adding: Void = images.add([file("lamp.png")])
    let piece = await sentCall(farEnd)
    #expect(!start.hasMessage, "an image on its way holds the message")
    await farEnd.write(
        resultLine(
            callNumber(piece), ImageAddReturns(received: 3, image: madeUpImage("b1"), atPos: 1)))
    await adding
    #expect(start.hasMessage)
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("session.start"))
    #expect(params(line)["images"] == .array([.string("b1")]))
    await farEnd.write(
        resultLine(
            callNumber(line),
            SessionStartReturns(
                session: MadeUp.session("made-up-new"),
                message: ItemId(rawValue: "made-up-message"), kept: false, atPos: 4)))
    await sent
    #expect(images.images.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewChatOnARepositoryStartsWithItsImages() async {
    let rig = ActRig(capabilities: withImages + ["coding"])
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    guard let images = start.images else {
        Issue.record("a start that can send takes images")
        return
    }
    start.pickOrLetGo(repo: "made-up/site")
    await add("b1", to: images, over: farEnd)
    async let sent: Void = start.send()
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.start"))
    #expect(params(line)["images"] == .array([.string("b1")]))
    await farEnd.write(
        resultLine(
            callNumber(line),
            CodeStartReturns(
                session: MadeUp.session("made-up-new"),
                message: ItemId(rawValue: "made-up-message"), atPos: 4)))
    await sent
    #expect(images.images.isEmpty)
}

@Test func theWordsOfAnOpenImageSayWhichItIs() {
    #expect(ImageWords.place(0, of: 1).text == "Image")
    #expect(ImageWords.place(1, of: 3).text == "2 of 3")
}
