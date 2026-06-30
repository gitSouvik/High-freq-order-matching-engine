"""tests/test_dll.py — Unit tests for DoublyLinkedList."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import pytest
from engine.dll import DoublyLinkedList, DLLNode


class TestDoublyLinkedList:
    def test_empty_list(self):
        dll = DoublyLinkedList()
        assert len(dll) == 0
        assert not dll
        assert dll.peek() is None

    def test_append_single(self):
        dll = DoublyLinkedList[int]()
        node = dll.append(42)
        assert isinstance(node, DLLNode)
        assert node.data == 42
        assert len(dll) == 1
        assert bool(dll)

    def test_append_multiple_fifo(self):
        dll = DoublyLinkedList[int]()
        dll.append(1); dll.append(2); dll.append(3)
        items = list(dll)
        assert items == [1, 2, 3]

    def test_popleft_order(self):
        dll = DoublyLinkedList[str]()
        dll.append("a"); dll.append("b"); dll.append("c")
        assert dll.popleft() == "a"
        assert dll.popleft() == "b"
        assert dll.popleft() == "c"
        assert len(dll) == 0

    def test_popleft_empty_raises(self):
        dll = DoublyLinkedList[int]()
        with pytest.raises(IndexError):
            dll.popleft()

    def test_remove_head(self):
        dll = DoublyLinkedList[int]()
        n1 = dll.append(10)
        dll.append(20); dll.append(30)
        dll.remove(n1)
        assert list(dll) == [20, 30]
        assert len(dll) == 2

    def test_remove_tail(self):
        dll = DoublyLinkedList[int]()
        dll.append(10); dll.append(20)
        n3 = dll.append(30)
        dll.remove(n3)
        assert list(dll) == [10, 20]

    def test_remove_middle(self):
        dll = DoublyLinkedList[int]()
        dll.append(1)
        n2 = dll.append(2)
        dll.append(3)
        dll.remove(n2)
        assert list(dll) == [1, 3]
        assert len(dll) == 2

    def test_remove_only_element(self):
        dll = DoublyLinkedList[int]()
        n = dll.append(99)
        dll.remove(n)
        assert len(dll) == 0
        assert dll.peek() is None

    def test_o1_remove_returns_data(self):
        dll = DoublyLinkedList[str]()
        node = dll.append("hello")
        result = dll.remove(node)
        assert result == "hello"

    def test_peek_does_not_mutate(self):
        dll = DoublyLinkedList[int]()
        dll.append(7)
        assert dll.peek() == 7
        assert dll.peek() == 7  # still there
        assert len(dll) == 1

    def test_large_sequence(self):
        dll = DoublyLinkedList[int]()
        N = 10_000
        nodes = [dll.append(i) for i in range(N)]
        assert len(dll) == N
        # Remove every other node
        for i in range(0, N, 2):
            dll.remove(nodes[i])
        assert len(dll) == N // 2
        remaining = list(dll)
        assert remaining == list(range(1, N, 2))
