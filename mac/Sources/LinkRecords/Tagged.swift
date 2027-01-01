// swift-format-ignore-file
// Written by scripts/owner_records_swift.py from contract/owner_link/.
// Do not edit it by hand: change the area's file there and run `make records`.

import Foundation

/// One thing in a session's timeline. A client that does not know a value of `kind` shows nothing
/// for it and does not fail.
public enum Item: Codable, Sendable, Equatable {
    case message(MessageItem)
    case step(StepItem)
    case question(Question)
    case reply(ReplyItem)
    case undo(UndoItem)
    case copySaved(CopySavedItem)
    case fact(FactItem)
    case marker(MarkerItem)
    case choice(ChoiceItem)
    case handed(HandedItem)
    case use(UseItem)
    /// A kind this app does not know. Every reader skips it.
    case unknown(kind: String)

    private enum TagKey: String, CodingKey {
        case tag = "kind"
    }

    /// Reads the tag, then the case it names.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: TagKey.self)
        let kind = try container.decode(String.self, forKey: .tag)
        switch kind {
        case "message": self = .message(try MessageItem(from: decoder))
        case "step": self = .step(try StepItem(from: decoder))
        case "question": self = .question(try Question(from: decoder))
        case "reply": self = .reply(try ReplyItem(from: decoder))
        case "undo": self = .undo(try UndoItem(from: decoder))
        case "copy_saved": self = .copySaved(try CopySavedItem(from: decoder))
        case "fact": self = .fact(try FactItem(from: decoder))
        case "marker": self = .marker(try MarkerItem(from: decoder))
        case "choice": self = .choice(try ChoiceItem(from: decoder))
        case "handed": self = .handed(try HandedItem(from: decoder))
        case "use": self = .use(try UseItem(from: decoder))
        default: self = .unknown(kind: kind)
        }
    }

    /// Writes the case. A kind this app does not know is never sent.
    public func encode(to encoder: any Encoder) throws {
        switch self {
        case .message(let value): try value.encode(to: encoder)
        case .step(let value): try value.encode(to: encoder)
        case .question(let value): try value.encode(to: encoder)
        case .reply(let value): try value.encode(to: encoder)
        case .undo(let value): try value.encode(to: encoder)
        case .copySaved(let value): try value.encode(to: encoder)
        case .fact(let value): try value.encode(to: encoder)
        case .marker(let value): try value.encode(to: encoder)
        case .choice(let value): try value.encode(to: encoder)
        case .handed(let value): try value.encode(to: encoder)
        case .use(let value): try value.encode(to: encoder)
        case .unknown(let kind):
            throw EncodingError.invalidValue(
                kind,
                EncodingError.Context(
                    codingPath: encoder.codingPath,
                    debugDescription: "An unknown Item is not sent."))
        }
    }
}

/// One thing that starts a job. A client that does not know a value of `kind` says that the job
/// starts in a way it cannot show.
public enum JobStart: Codable, Sendable, Equatable {
    case times(AtTimesStart)
    case every(EveryStart)
    case once(OnceStart)
    case email(EmailStart)
    /// A kind this app does not know. Every reader skips it.
    case unknown(kind: String)

    private enum TagKey: String, CodingKey {
        case tag = "kind"
    }

    /// Reads the tag, then the case it names.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: TagKey.self)
        let kind = try container.decode(String.self, forKey: .tag)
        switch kind {
        case "times": self = .times(try AtTimesStart(from: decoder))
        case "every": self = .every(try EveryStart(from: decoder))
        case "once": self = .once(try OnceStart(from: decoder))
        case "email": self = .email(try EmailStart(from: decoder))
        default: self = .unknown(kind: kind)
        }
    }

    /// Writes the case. A kind this app does not know is never sent.
    public func encode(to encoder: any Encoder) throws {
        switch self {
        case .times(let value): try value.encode(to: encoder)
        case .every(let value): try value.encode(to: encoder)
        case .once(let value): try value.encode(to: encoder)
        case .email(let value): try value.encode(to: encoder)
        case .unknown(let kind):
            throw EncodingError.invalidValue(
                kind,
                EncodingError.Context(
                    codingPath: encoder.codingPath,
                    debugDescription: "An unknown JobStart is not sent."))
        }
    }
}

/// One thing a saved event changed. A client replaces what it holds under the same id. A client
/// that does not know a value of `kind` skips that change.
public enum Change: Codable, Sendable, Equatable {
    case session(SessionChange)
    case run(RunChange)
    case item(ItemChange)
    case notice(NoticeChange)
    case sessionDeleted(SessionDeleted)
    /// A kind this app does not know. Every reader skips it.
    case unknown(kind: String)

    private enum TagKey: String, CodingKey {
        case tag = "kind"
    }

    /// Reads the tag, then the case it names.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: TagKey.self)
        let kind = try container.decode(String.self, forKey: .tag)
        switch kind {
        case "session": self = .session(try SessionChange(from: decoder))
        case "run": self = .run(try RunChange(from: decoder))
        case "item": self = .item(try ItemChange(from: decoder))
        case "notice": self = .notice(try NoticeChange(from: decoder))
        case "session_deleted": self = .sessionDeleted(try SessionDeleted(from: decoder))
        default: self = .unknown(kind: kind)
        }
    }

    /// Writes the case. A kind this app does not know is never sent.
    public func encode(to encoder: any Encoder) throws {
        switch self {
        case .session(let value): try value.encode(to: encoder)
        case .run(let value): try value.encode(to: encoder)
        case .item(let value): try value.encode(to: encoder)
        case .notice(let value): try value.encode(to: encoder)
        case .sessionDeleted(let value): try value.encode(to: encoder)
        case .unknown(let kind):
            throw EncodingError.invalidValue(
                kind,
                EncodingError.Context(
                    codingPath: encoder.codingPath,
                    debugDescription: "An unknown Change is not sent."))
        }
    }
}

/// A live signal. A client that does not know a value of `kind` skips it.
public enum Signal: Codable, Sendable, Equatable {
    case status(StatusSignal)
    case collection(CollectionSignal)
    case queue(QueueSignal)
    case waiting(WaitingSignal)
    case writing(WritingSignal)
    case thinking(ThinkingSignal)
    case commentWork(CommentWorkSignal)
    case operation(OperationSignal)
    case dropped(DroppedSignal)
    /// A kind this app does not know. Every reader skips it.
    case unknown(kind: String)

    private enum TagKey: String, CodingKey {
        case tag = "kind"
    }

    /// Reads the tag, then the case it names.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: TagKey.self)
        let kind = try container.decode(String.self, forKey: .tag)
        switch kind {
        case "status": self = .status(try StatusSignal(from: decoder))
        case "collection": self = .collection(try CollectionSignal(from: decoder))
        case "queue": self = .queue(try QueueSignal(from: decoder))
        case "waiting": self = .waiting(try WaitingSignal(from: decoder))
        case "writing": self = .writing(try WritingSignal(from: decoder))
        case "thinking": self = .thinking(try ThinkingSignal(from: decoder))
        case "comment_work": self = .commentWork(try CommentWorkSignal(from: decoder))
        case "operation": self = .operation(try OperationSignal(from: decoder))
        case "dropped": self = .dropped(try DroppedSignal(from: decoder))
        default: self = .unknown(kind: kind)
        }
    }

    /// Writes the case. A kind this app does not know is never sent.
    public func encode(to encoder: any Encoder) throws {
        switch self {
        case .status(let value): try value.encode(to: encoder)
        case .collection(let value): try value.encode(to: encoder)
        case .queue(let value): try value.encode(to: encoder)
        case .waiting(let value): try value.encode(to: encoder)
        case .writing(let value): try value.encode(to: encoder)
        case .thinking(let value): try value.encode(to: encoder)
        case .commentWork(let value): try value.encode(to: encoder)
        case .operation(let value): try value.encode(to: encoder)
        case .dropped(let value): try value.encode(to: encoder)
        case .unknown(let kind):
            throw EncodingError.invalidValue(
                kind,
                EncodingError.Context(
                    codingPath: encoder.codingPath,
                    debugDescription: "An unknown Signal is not sent."))
        }
    }
}

/// Proof that the owner was present for one challenge or one question.
public enum Proof: Codable, Sendable, Equatable {
    case presence(PresenceProof)
    case signature(SignatureProof)
    case code(CodeProof)
    /// A kind this app does not know. Every reader skips it.
    case unknown(kind: String)

    private enum TagKey: String, CodingKey {
        case tag = "kind"
    }

    /// Reads the tag, then the case it names.
    public init(from decoder: any Decoder) throws {
        let container = try decoder.container(keyedBy: TagKey.self)
        let kind = try container.decode(String.self, forKey: .tag)
        switch kind {
        case "presence": self = .presence(try PresenceProof(from: decoder))
        case "signature": self = .signature(try SignatureProof(from: decoder))
        case "code": self = .code(try CodeProof(from: decoder))
        default: self = .unknown(kind: kind)
        }
    }

    /// Writes the case. A kind this app does not know is never sent.
    public func encode(to encoder: any Encoder) throws {
        switch self {
        case .presence(let value): try value.encode(to: encoder)
        case .signature(let value): try value.encode(to: encoder)
        case .code(let value): try value.encode(to: encoder)
        case .unknown(let kind):
            throw EncodingError.invalidValue(
                kind,
                EncodingError.Context(
                    codingPath: encoder.codingPath,
                    debugDescription: "An unknown Proof is not sent."))
        }
    }
}
