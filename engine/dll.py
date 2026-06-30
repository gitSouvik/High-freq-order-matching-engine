"""
engine/dll.py
─────────────
Intrusive doubly linked list used to maintain FIFO order queues at each
price level in the order book.

Why a DLL?
  • O(1) append to tail  → enqueue new resting orders.
  • O(1) remove by node  → cancel any order in O(1) given a direct pointer.
  • O(1) popleft         → match the oldest (highest-priority) order first.

The order_map in OrderBook maps every live order_id → its DLLNode, giving
direct-pointer access without any search.
"""

from __future__ import annotations

from typing import Generic, Iterator, Optional, TypeVar

T = TypeVar("T")


class DLLNode(Generic[T]):
    """
    A single node in a doubly linked list.

    Uses __slots__ to minimise per-node memory overhead — important when
    the book holds tens of thousands of resting orders simultaneously.
    """

    __slots__ = ("data", "prev", "next")

    def __init__(self, data: T) -> None:
        self.data: T = data
        self.prev: Optional[DLLNode[T]] = None
        self.next: Optional[DLLNode[T]] = None

    def __repr__(self) -> str:
        return f"DLLNode({self.data!r})"


class DoublyLinkedList(Generic[T]):
    """
    Doubly linked list with O(1) append, remove, and popleft.

    Interface
    ---------
    append(data)  → DLLNode[T]   Enqueue at tail.
    remove(node)  → T            Remove a node by direct pointer.
    popleft()     → T            Dequeue from head (FIFO oldest-first).
    peek()        → T | None     Head data without removal.
    __len__()     → int
    __iter__()    → Iterator[T]  Head → tail traversal.
    """

    def __init__(self) -> None:
        self._head: Optional[DLLNode[T]] = None
        self._tail: Optional[DLLNode[T]] = None
        self._size: int = 0

    # ── Mutations ────────────────────────────────────────────────────────────

    def append(self, data: T) -> DLLNode[T]:
        """
        Append *data* to the tail. O(1).

        Returns the new node — callers store this pointer in the order_map
        to enable future O(1) cancellation.
        """
        node = DLLNode(data)
        if self._tail is None:
            self._head = self._tail = node
        else:
            node.prev = self._tail
            self._tail.next = node
            self._tail = node
        self._size += 1
        return node

    def remove(self, node: DLLNode[T]) -> T:
        """
        Remove *node* from the list. O(1).

        The caller must hold a direct pointer to the node (not O(n) search).
        This is the key to O(1) order cancellation.
        """
        if node.prev is not None:
            node.prev.next = node.next
        else:
            # node is the head
            self._head = node.next

        if node.next is not None:
            node.next.prev = node.prev
        else:
            # node is the tail
            self._tail = node.prev

        node.prev = node.next = None   # help GC + detect double-remove
        self._size -= 1
        return node.data

    def popleft(self) -> T:
        """Remove and return head data (oldest = highest priority). O(1)."""
        if self._head is None:
            raise IndexError("popleft from empty DoublyLinkedList")
        return self.remove(self._head)

    # ── Non-mutating ─────────────────────────────────────────────────────────

    def peek(self) -> Optional[T]:
        """Return head data without removing. O(1)."""
        return self._head.data if self._head is not None else None

    # ── Protocol ─────────────────────────────────────────────────────────────

    def __len__(self) -> int:
        return self._size

    def __bool__(self) -> bool:
        return self._size > 0

    def __iter__(self) -> Iterator[T]:
        node = self._head
        while node is not None:
            yield node.data
            node = node.next

    def __repr__(self) -> str:
        items = list(self)
        return f"DoublyLinkedList({items!r})"
