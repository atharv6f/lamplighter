"""What one call of the loop gives back: a run's end, a wait, or a failure."""

from lamplighter.core.approval_step import Waiting
from lamplighter.core.hold_step import Holding
from lamplighter.core.model_wait import AwaitingModel
from lamplighter.core.right_of_way import GaveWay
from lamplighter.core.run_ending import TurnEnd
from lamplighter.core.sign_in_wait import AwaitingSignIn
from lamplighter.ports import Failure

type Paused = Waiting | Holding | AwaitingModel | AwaitingSignIn | GaveWay

# The same five, for `isinstance`.
PAUSED = (Waiting, Holding, AwaitingModel, AwaitingSignIn, GaveWay)

type Turned = TurnEnd | Paused | Failure | None
