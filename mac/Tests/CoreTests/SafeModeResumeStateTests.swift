// The page before leaving safe mode: it lists every waiting message, oldest
// first, names each one's chat, and both ways of leaving carry the ids of
// exactly the messages it drew.

import Foundation
import LinkRecords
import TestKit
import Testing
import Words

@testable import Core

private let london = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")
private let tokyo = DrawingZone(ownerZone: "Asia/Tokyo", orThisMacs: "UTC")

private func session(_ id: String, name: String? = nil) -> Session {
    MadeUp.session(id, with: name.map { ["name": .string($0)] } ?? [:])
}

private func waiting(
    _ id: String, in session: Session, at time: String, from place: String = "mac"
) -> WaitingMessage {
    let plain = MadeUp.waiting(id, session: session)
    let message = MessageItem(
        id: plain.message.id, at: Time(text: time)!, text: plain.message.text,
        sentFrom: Place(rawValue: place), run: nil, kept: true, takenBack: false)
    return WaitingMessage(session: session, message: message)
}

@MainActor private func store(_ messages: [WaitingMessage], state: String = "safe_mode") -> Store {
    let store = Store()
    store.waiting = messages
    store.status = MadeUp.status(state)
    return store
}

@MainActor @Test func everyWaitingMessageIsListedOldestFirstWithItsChat() {
    let plants = session("ses_a", name: "Plant watering")
    let phone = session("ses_b")
    let page = safeModeResumeState(
        store: store([
            waiting("itm_1", in: plants, at: "2026-12-09T13:42:00Z"),
            waiting("itm_2", in: phone, at: "2026-12-09T14:03:00Z", from: "phone"),
        ]),
        zone: london)
    #expect(page.heading == "2 messages are waiting")
    #expect(page.messages.map(\.id.rawValue) == ["itm_1", "itm_2"])
    #expect(page.messages.map(\.time) == ["1:42 PM", "2:03 PM"])
    #expect(page.messages.map(\.chat) == [.chat(.named(RecordText("Plant watering"))), .fromPhone])
    #expect(page.inSafeMode)
}

@MainActor @Test func bothWaysOfLeavingCarryExactlyTheMessagesDrawn() {
    let chat = session("ses_a", name: "Invoices for 2026")
    let page = safeModeResumeState(
        store: store([
            waiting("itm_1", in: chat, at: "2026-12-09T13:42:00Z"),
            waiting("itm_2", in: chat, at: "2026-12-09T13:55:00Z"),
        ]),
        zone: london)
    let drawn = [ItemId(rawValue: "itm_1"), ItemId(rawValue: "itm_2")]
    #expect(page.runThem == ServiceResumeParams(setAside: [], seen: drawn))
    #expect(page.setThemAside == ServiceResumeParams(setAside: drawn, seen: drawn))
}

@MainActor @Test func aNamedChatTypedOnThePhoneKeepsItsName() {
    let page = safeModeResumeState(
        store: store([
            waiting(
                "itm_1", in: session("ses_a", name: "Lisbon trip"), at: "2026-12-09T13:42:00Z",
                from: "phone")
        ]),
        zone: london)
    #expect(page.messages.map(\.chat) == [.chat(.named(RecordText("Lisbon trip")))])
}

@MainActor @Test func oneOrNoMessageIsSaidAsSuch() {
    let chat = session("ses_a", name: "Evening notes")
    #expect(
        safeModeResumeState(
            store: store([waiting("itm_1", in: chat, at: "2026-12-09T13:42:00Z")]), zone: london
        ).heading == "1 message is waiting")
    let none = safeModeResumeState(store: store([]), zone: london)
    #expect(none.heading == "No messages are waiting")
    #expect(none.runThem == ServiceResumeParams(setAside: [], seen: []))
}

@MainActor @Test func eachTimeIsTheOwnersClock() {
    let chat = session("ses_a", name: "Evening notes")
    let page = safeModeResumeState(
        store: store([waiting("itm_1", in: chat, at: "2026-12-09T13:42:00Z")]), zone: tokyo)
    #expect(page.messages.map(\.time) == ["10:42 PM"])
}

@MainActor @Test func aServiceNotInSafeModeIsSaid() {
    #expect(
        safeModeResumeState(store: store([], state: "serving"), zone: london).inSafeMode == false)
}
