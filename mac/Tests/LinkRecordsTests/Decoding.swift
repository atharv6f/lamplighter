// The generated records read what the contract says a reader of results must
// read, refuse what it must refuse, and write exactly what they hold.

import Foundation
import LinkRecords
import Testing

/// Reads a value of the type from JSON written as text.
private func read<Value: Decodable>(_ type: Value.Type, _ text: String) throws -> Value {
    try JSONDecoder().decode(type, from: Data(text.utf8))
}

/// Writes a value as JSON, then reads it back as any JSON, so two can be compared
/// whatever order the keys were written in.
private func written<Value: Encodable>(_ value: Value) throws -> Json {
    try JSONDecoder().decode(Json.self, from: JSONEncoder().encode(value))
}

@Test func aFieldTheRecordDoesNotHaveIsIgnored() throws {
    let unseen = try read(
        Unseen.self, #"{"start": 1, "end": 2, "name": "ZERO WIDTH SPACE", "newer": [true]}"#)
    #expect(unseen == Unseen(start: 1, end: 2, name: "ZERO WIDTH SPACE"))
}

@Test func aValueTheListDoesNotHaveIsKeptAsItsText() throws {
    let kind = try read(FailureKind.self, #""made_up_kind""#)
    #expect(kind.rawValue == "made_up_kind")
    #expect(!FailureKind.known.contains(kind))
    #expect(try written(kind) == .string("made_up_kind"))
}

@Test func aKnownValueIsItsNamedConstant() throws {
    #expect(try read(FailureKind.self, #""needs_user""#) == FailureKind.needsUser)
}

@Test func aCaseTheTaggedRecordDoesNotHaveIsUnknown() throws {
    let proof = try read(Proof.self, #"{"kind": "made_up_proof", "by": "touch_id"}"#)
    #expect(proof == .unknown(kind: "made_up_proof"))
}

@Test func aKnownCaseIsReadIntoItsRecord() throws {
    let proof = try read(Proof.self, #"{"kind": "presence", "by": "touch_id"}"#)
    #expect(proof == .presence(PresenceProof(by: "touch_id")))
}

@Test func aCaseIsWrittenWithItsTag() throws {
    let proof = Proof.presence(PresenceProof(by: "mac_password"))
    #expect(
        try written(proof) == .object(["kind": .string("presence"), "by": .string("mac_password")]))
}

@Test func anUnknownCaseIsNeverWritten() {
    #expect(throws: EncodingError.self) {
        try JSONEncoder().encode(Proof.unknown(kind: "made_up_proof"))
    }
}

@Test func aMissingFieldThatIsNotOptionalFails() {
    #expect(throws: DecodingError.self) {
        try read(Unseen.self, #"{"start": 1, "name": "ZERO WIDTH SPACE"}"#)
    }
}

@Test func aValueOfTheWrongFormFails() {
    #expect(throws: DecodingError.self) {
        try read(Unseen.self, #"{"start": "one", "end": 2, "name": "ZERO WIDTH SPACE"}"#)
    }
}

@Test func anOptionalFieldMayBeLeftOutOrNullAndIsNotWrittenWhenEmpty() throws {
    let left = try read(SessionRenameParams.self, #"{"session": "ses_made_up"}"#)
    let withNull = try read(SessionRenameParams.self, #"{"session": "ses_made_up", "name": null}"#)
    #expect(left.name == nil)
    #expect(withNull == left)
    #expect(try written(left) == .object(["session": .string("ses_made_up")]))
}

@Test func aFieldNamedWithASwiftWordIsReadAndWritten() throws {
    let name = try read(
        JobName.self, #"{"job": "made-up-job", "kept_here": true, "rehearsal": false}"#)
    #expect(name.keptHere)
    #expect(
        try written(name)
            == .object([
                "job": .string("made-up-job"), "kept_here": .bool(true), "rehearsal": .bool(false),
            ]))
}

@Test func aFieldIsWrittenUnderTheContractsOwnName() throws {
    let returns = try read(SessionRenameReturns.self, #"{"at_pos": 4}"#)
    #expect(try written(returns) == .object(["at_pos": .int(4)]))
}

@Test func anActsParamsHoldNeitherARequestIdNorAConfirmation() throws {
    let params = try written(
        SessionRenameParams(session: SessionId(rawValue: "ses_made_up"), name: "Made up"))
    guard case .object(let fields) = params else {
        Issue.record("The params are not an object")
        return
    }
    #expect(fields["request_id"] == nil)
    #expect(fields["confirm"] == nil)
}

@Test func aWholeNumberInJsonStaysWhole() throws {
    #expect(try read(Json.self, "7") == .int(7))
    #expect(try read(Json.self, "2.5") == .double(2.5))
    #expect(try read(Json.self, "true") == .bool(true))
    #expect(try read(Json.self, #"[null, "two"]"#) == .array([.null, .string("two")]))
}

@Test func aTimeIsReadWithOrWithoutAFractionAndKeepsItsText() throws {
    let plain = try read(Time.self, #""2026-12-09T22:15:04Z""#)
    #expect(plain.date == Date(timeIntervalSince1970: 1_796_854_504))
    let fraction = try read(Time.self, #""2026-12-09T22:15:04.250Z""#)
    #expect(fraction.date == Date(timeIntervalSince1970: 1_796_854_504.25))
    #expect(fraction.text == "2026-12-09T22:15:04.250Z")
    #expect(try written(fraction) == .string("2026-12-09T22:15:04.250Z"))
    #expect(plain < fraction)
}

@Test func twoTextsOfOneMomentAreTheSameTime() throws {
    let plain = try read(Time.self, #""2026-12-09T22:15:04Z""#)
    let zeros = try read(Time.self, #""2026-12-09T22:15:04.000Z""#)
    #expect(plain == zeros)
    #expect(Set([plain, zeros]).count == 1)
}

@Test func aTimeMadeByTheAppIsWrittenToTheWholeSecondInTheServicesForm() {
    // The service takes a time only with milliseconds and a Z.
    let made = Time(Date(timeIntervalSince1970: 1_796_854_504.9))
    #expect(made.text == "2026-12-09T22:15:04.000Z")
    #expect(Time(text: made.text) == made)
}

@Test(arguments: [
    "2026-12-09 22:15:04Z",
    "2026-12-09T22:15:04",
    "2026-12-09T22:15:04+00:00",
    "2026-02-30T22:15:04Z",
    "2026-12-09T25:15:04Z",
    "2026-12-09T22:15:04.Z",
    "2026-12-09T22:15:04.2aZ",
    "",
])
func aTextThatIsNotATimeIsRefused(text: String) {
    #expect(Time(text: text) == nil)
}

@Test func anIdIsReadAndWrittenAsItsText() throws {
    let id = try read(SessionId.self, #""ses_made_up""#)
    #expect(id == SessionId(rawValue: "ses_made_up"))
    #expect(try written(id) == .string("ses_made_up"))
}
