// The images and files beside a draft: each goes to the service in pieces as
// soon as it is added, waits there under its id, and goes with the message by
// that id. One that does not come through holds the message, and the line
// under them says why.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

// The test library has an `Attachment` of its own.
private typealias Attachment = Core.Attachment

private let withFiles = ["link", "sessions", "run_record", "images", "files"]

func madeUpImage(_ id: String, bytes: Int = 3) -> MessageImage {
    MessageImage(
        blob: BlobRef(id: id, bytes: bytes), mediaType: "image/png", width: 40, height: 30)
}

private func params(_ line: [String: Json]) -> [String: Json] {
    guard case .object(let params) = line["params"] else { return [:] }
    return params
}

private func picture(_ name: String?, bytes: Int = 3) -> PickedFile {
    PickedFile(name: name, kind: .image, data: Data(repeating: 7, count: bytes))
}

private func paper(_ name: String, bytes: Int = 3) -> PickedFile {
    PickedFile(name: name, kind: .file, data: Data(repeating: 7, count: bytes))
}

func madeUpFile(
    _ id: String, name: String = "lamps.pdf", kind: AttachedFileKind = .pdf, pages: Int? = 4,
    pictures: Int = 0
) -> MessageFile {
    MessageFile(
        name: name, fileKind: kind, blob: BlobRef(id: id, bytes: 3), pages: pages,
        pictures: pictures)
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
@MainActor private func add(_ id: String, to added: Attachments, over farEnd: PipeFarEnd) async {
    async let adding: Void = added.add([picture("\(id).png")])
    await openNext(farEnd, as: id)
    await adding
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageGoesInPiecesUnderOneIdAndIsReady() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    #expect(added.offered)
    let size = Limits.attachmentPieceBytes + 5
    async let adding: Void = added.add([picture("lamp.png", bytes: size)])
    let first = params(await answerPiece(farEnd, received: Limits.attachmentPieceBytes))
    #expect(added.all.map(\.state) == [.adding])
    #expect(!added.allReady)
    let second = params(await answerPiece(farEnd, received: size, image: madeUpImage("b1")))
    await adding
    #expect(first["upload"] == second["upload"])
    #expect(first["offset"] == .int(0))
    #expect(second["offset"] == .int(Limits.attachmentPieceBytes))
    #expect(second["size"] == .int(size))
    #expect(second["base64"] == .string(Data(repeating: 7, count: 5).base64EncodedString()))
    #expect(added.all.map(\.state) == [.image(madeUpImage("b1"))])
    #expect(added.allReady)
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
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    async let adding: Void = added.add([picture(nil, bytes: Limits.attachmentPieceBytes * 3)])
    let line = await sentCall(farEnd)
    added.remove(added.all[0].id)
    await farEnd.write(
        resultLine(
            callNumber(line), ImageAddReturns(received: Limits.attachmentPieceBytes, atPos: 1)))
    await adding
    #expect(added.all.isEmpty)
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatGetsNoFurtherEndsTheImage() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    async let adding: Void = added.add([picture(nil, bytes: Limits.attachmentPieceBytes * 2)])
    await answerPiece(farEnd, received: 0)
    await adding
    #expect(added.all.map(\.state) == [.failed(nil)])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageTheServiceCantOpenSaysWhyAndHoldsTheMessage()
    async
{
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    async let adding: Void = added.add([picture("notes.png")])
    let line = await sentCall(farEnd)
    let refusal = madeUpRefusal("bad_request", kind: .invalidInput)
    await farEnd.write(refusalLine(callNumber(line), refusal))
    await adding
    #expect(!added.allReady)
    let note = attachmentsNote(added, answering: [])
    #expect(note == .notAdded(.image, name: RecordText("notes.png"), why: refusal.message))
    #expect(note?.holdsMessage == true)
    added.remove(added.all[0].id)
    #expect(added.allReady)
    #expect(attachmentsNote(added, answering: []) == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func onlyAsManyAsAMessageHoldsAreTaken() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    let files = (0...Limits.messageImages).map { picture("\($0).png") }
    async let adding: Void = added.add(files)
    for number in 0..<Limits.messageImages { await openNext(farEnd, as: "b\(number)") }
    await adding
    #expect(added.all.count == Limits.messageImages)
    let note = attachmentsNote(added, answering: [])
    #expect(note == .tooMany(.image))
    #expect(note?.holdsMessage == false)
    added.remove(added.all[0].id)
    #expect(added.tooMany == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theNoteNamesAModelThatCantSee() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    let blind = seeing("made-up-local", here: true, sees: false)
    let sighted = seeing("made-up-paid", here: false, sees: true)
    #expect(attachmentsNote(added, answering: [blind]) == nil)
    await add("b1", to: added, over: farEnd)
    #expect(attachmentsNote(added, answering: []) == nil)
    // The service gives the message to the one behind it, which sees.
    #expect(attachmentsNote(added, answering: [blind, sighted]) == nil)
    #expect(
        attachmentsNote(added, answering: [blind])
            == .unseen(model: RecordText("made-up-local"), onThisMac: true, what: .images))
    // An older service says nothing of it.
    #expect(
        attachmentsNote(added, answering: [seeing("made-up-local", here: true, sees: nil)]) == nil)
}

/// A made-up model that sees images, or not.
private func seeing(_ name: String, here: Bool, sees: Bool?) -> Model {
    Model(name: name, onThisMac: here, priced: !here, images: sees, thinking: [])
}

@Test func theModelsAnsweringAreTheOnesOfTheChatsRoute() {
    let models = ModelListReturns(
        models: ["local", "paid", "other"].map { seeing($0, here: $0 != "paid", sees: true) },
        routes: ["default": ["paid", "other"], "private": ["local", "gone", "paid"]],
        movedUp: 0, rev: Rev(rawValue: "made-up-rev"), atPos: 2)
    func names(own: String? = nil, isKept: Bool) -> [String] {
        modelsAnswering(own: own, isKept: isKept, models).map(\.name)
    }
    #expect(names(isKept: false) == ["paid", "other"])
    // One the settings no longer hold, and a paid one, can't answer it.
    #expect(names(isKept: true) == ["local"])
    // A chat's own model takes the main one's place, before the backup.
    #expect(names(own: "local", isKept: false) == ["local", "other"])
    #expect(names(own: "other", isKept: false) == ["other"])
    #expect(names(own: "gone", isKept: false) == ["paid", "other"])
    // In a chat kept on this Mac too, unless it is a paid one.
    #expect(names(own: "other", isKept: true) == ["other"])
    #expect(names(own: "local", isKept: true) == ["local", "other"])
    #expect(names(own: "paid", isKept: true) == ["local"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aServiceThatTakesNoImagesOffersNone() async {
    let rig = ActRig()
    _ = await rig.link.connect()
    #expect(!rig.runner.attachments().offered)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewChatStartsWithItsImagesAndNoWords() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    #expect(!start.hasMessage)
    guard let added = start.attachments else {
        Issue.record("a start that can send takes files")
        return
    }
    async let adding: Void = added.add([picture("lamp.png")])
    let piece = await sentCall(farEnd)
    #expect(!start.hasMessage, "an image on its way holds the message")
    await farEnd.write(
        resultLine(
            callNumber(piece), ImageAddReturns(received: 3, image: madeUpImage("b1"), atPos: 1)))
    await adding
    #expect(start.hasMessage)
    async let sent: Void = start.send(sendOut: false)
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
    #expect(added.all.isEmpty)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatInARepositoryStartsWithItsImages() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.pickOrLetGo(repo: "made-up/garden")
    async let adding: Void? = start.attachments?.add([picture("lamp.png")])
    let piece = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(piece), ImageAddReturns(received: 3, image: madeUpImage("b1"), atPos: 1)))
    _ = await adding
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("code.start"))
    #expect(params(line)["repos"] == .array([.string("made-up/garden")]))
    #expect(params(line)["images"] == .array([.string("b1")]))
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("bad_request", kind: .invalidInput)))
    await sent
    #expect(start.attachments?.all.count == 1, "a refused message keeps its images")
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFileGoesByItsNameAndIsWhatTheServiceReadOfIt()
    async
{
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    let size = Limits.attachmentPieceBytes + 5
    async let adding: Void = added.add([paper("lamps.pdf", bytes: size)])
    let first = await answerFilePiece(farEnd, received: Limits.attachmentPieceBytes)
    #expect(added.all.map(\.state) == [.adding])
    let second = await answerFilePiece(farEnd, received: size, file: madeUpFile("f1"))
    await adding
    for piece in [first, second] {
        #expect(piece["name"] == .string("lamps.pdf"))
        #expect(piece["upload"] == first["upload"])
    }
    #expect(second["offset"] == .int(Limits.attachmentPieceBytes))
    #expect(added.all.map(\.state) == [.file(madeUpFile("f1"))])
    #expect(added.allReady)
    #expect(fileIds(of: added.all) == ["f1"])
    #expect(imageIds(of: added.all) == nil)
}

@discardableResult
private func answerFilePiece(
    _ farEnd: PipeFarEnd, received: Int, file: MessageFile? = nil
) async -> [String: Json] {
    let line = await sentCall(farEnd)
    #expect(line["method"] == .string("file.add"))
    await farEnd.write(
        resultLine(callNumber(line), FileAddReturns(received: received, file: file, atPos: 1)))
    return params(line)
}

/// Holds these files beside a draft, as if the service had read them.
@MainActor private func holding(_ files: [MessageFile], of rig: ActRig) -> Attachments {
    let added = rig.runner.attachments()
    added.putBack(
        files.map {
            Attachment(id: $0.blob.id, name: RecordText($0.name), kind: .file, state: .file($0))
        })
    return added
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFileThisMacCouldNotReadIsNeverSent() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let added = rig.runner.attachments()
    await added.add([PickedFile(name: "a folder", kind: .file, data: nil)])
    #expect(
        attachmentsNote(added, answering: [])
            == .notAdded(.file, name: RecordText("a folder"), why: nil))
    #expect(await rig.link.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func imagesAndFilesEachHaveTheirOwnMost() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let held = (0..<Limits.messageFiles).map { madeUpFile("f\($0)") }
    let added = holding(held, of: rig)
    async let adding: Void = added.add([paper("one-more.pdf"), picture("lamp.png")])
    await openNext(farEnd, as: "b1")
    await adding
    #expect(added.all.map(\.kind) == held.map { _ in .file } + [.image])
    #expect(attachmentsNote(added, answering: []) == .tooMany(.file))
}

@MainActor @Test func theNoteSaysWhatOfAPdfAModelThatCantSeeMisses() {
    let rig = ActRig(capabilities: withFiles)
    let blind = seeing("made-up-local", here: true, sees: false)
    func note(_ files: [MessageFile]) -> AttachmentsNote? {
        attachmentsNote(holding(files, of: rig), answering: [blind])
    }
    func misses(_ what: Missed) -> AttachmentsNote {
        .unseen(model: RecordText("made-up-local"), onThisMac: true, what: what)
    }
    let words = madeUpFile("words"), mixed = madeUpFile("mixed", pages: 4, pictures: 1)
    let scan = madeUpFile("scan", pages: 4, pictures: 4)
    let longScan = madeUpFile("long", pages: 90, pictures: Limits.messageImages)
    #expect(note([words, madeUpFile("text", kind: .text, pages: nil)]) == nil)
    #expect(note([words, mixed]) == misses(.somePages))
    #expect(note([mixed, scan]) == misses(.wholeFile))
    #expect(note([longScan]) == misses(.wholeFile))
    // It can read the rest of one, and nothing of the other.
    #expect(!misses(.somePages).holdsMessage)
    #expect(misses(.wholeFile).holdsMessage)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNewChatStartsWithItsFiles() async {
    let rig = ActRig(capabilities: withFiles)
    let farEnd = await rig.link.connect()
    let start = HomeStart(acts: rig.runner, navigation: Navigation())
    start.attachments?.putBack(holding([madeUpFile("f1")], of: rig).all)
    #expect(start.hasMessage)
    async let sent: Void = start.send(sendOut: false)
    let line = await sentCall(farEnd)
    #expect(params(line)["files"] == .array([.string("f1")]))
    #expect(params(line)["images"] == nil)
    await farEnd.write(
        refusalLine(callNumber(line), madeUpRefusal("bad_request", kind: .invalidInput)))
    await sent
    #expect(start.attachments?.all.count == 1, "a refused message keeps its files")
}

@Test func aFilesWordsSayItsKindAndItsPages() {
    #expect(AttachmentWords.kind(of: madeUpFile("f", pages: 1)).text == "PDF, 1 page")
    #expect(AttachmentWords.kind(of: madeUpFile("f", pages: 12)).text == "PDF, 12 pages")
    #expect(AttachmentWords.kind(of: madeUpFile("f", kind: .text, pages: nil)).text == "Text")
    #expect(AttachmentWords.kind(of: madeUpFile("f", kind: .workbook, pages: nil)).text == "Excel")
    #expect(AttachmentWords.kind(of: madeUpFile("f", kind: .word, pages: nil)).text == "Word")
}

@Test func theWordsOfAnOpenImageSayWhichItIs() {
    #expect(ImageWords.place(0, of: 1).text == "Image")
    #expect(ImageWords.place(1, of: 3).text == "2 of 3")
}
