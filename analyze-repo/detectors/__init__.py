"""Registro dos detectors disponíveis. Para criar um padrão novo: crie a classe e adicione aqui."""
from detectors.chain_of_responsibility import ChainOfResponsibilityDetector
from detectors.composite import CompositeDetector
from detectors.decorator import DecoratorDetector
from detectors.facade import FacadeDetector
from detectors.observer import ObserverDetector
from detectors.state import StateDetector

DETECTORS = {
    "facade": FacadeDetector,
    "chain_of_responsibility": ChainOfResponsibilityDetector,
    "observer": ObserverDetector,
    "state": StateDetector,
    "composite": CompositeDetector,
    "decorator": DecoratorDetector,
}
