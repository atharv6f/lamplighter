// The files of a chat's images: put together from their pieces, read once
// while they are held, and none for one that can't be read whole.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private func piece(_ words: String, next: Int?) -> RecordBlobReturns {
    RecordBlobReturns(
        base64: Data(words.utf8).base64EncodedString(), nextOffset: next, atPos: 1)
}

@MainActor private func answer(_ farEnd: PipeFarEnd, _ pieces: [RecordBlobReturns]) async {
    for piece in pieces {
        let line = await sentCall(farEnd)
        #expect(line["method"] == .string("record.blob"))
        // Without this a text file comes as its words, and not as bytes.
        guard case .object(let params) = line["params"] else { return }
        #expect(params["as_base64"] == .bool(true))
        await farEnd.write(resultLine(callNumber(line), piece))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImagesPiecesAreReadInOrderAndOnlyOnce() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let files = ImageFiles(client: rig.client)
    let image = madeUpImage("b1", bytes: 6)
    async let read = files.data(of: image)
    await answer(farEnd, [piece("abc", next: 3), piece("def", next: nil)])
    #expect(await read == Data("abcdef".utf8))
    #expect(await files.data(of: image) == Data("abcdef".utf8))
    #expect(await rig.nextIsOnlyARead(farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anImageThatCantBeReadWholeGivesNothing() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let files = ImageFiles(client: rig.client)
    async let standsStill = files.data(of: madeUpImage("b1"))
    await answer(farEnd, [piece("abc", next: 0)])
    #expect(await standsStill == nil)
    async let isText = files.data(of: madeUpImage("b2"))
    await answer(farEnd, [RecordBlobReturns(atPos: 1)])
    #expect(await isText == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func theFileReadFirstIsLetGoWhenTheyAreTooMany() async {
    let rig = LoaderRig()
    let farEnd = await rig.connect()
    let files = ImageFiles(client: rig.client, mostHeld: 5)
    for id in ["b1", "b2"] {
        async let read = files.data(of: madeUpImage(id))
        await answer(farEnd, [piece("abc", next: nil)])
        _ = await read
    }
    #expect(await files.data(of: madeUpImage("b2")) == Data("abc".utf8))
    #expect(await rig.nextIsOnlyARead(farEnd))
    async let again = files.data(of: madeUpImage("b1"))
    await answer(farEnd, [piece("abc", next: nil)])
    #expect(await again == Data("abc".utf8))
}
