# COE303 Project 2 – Phase 1

Run everything on Linux (unnamed semaphores `sem_init` do not work on macOS).

## How to compile and run

```
# Q1 - Dining Philosophers
gcc -Wall -pthread diningPhilosophersProblem.c -lpthread -o diningPhilosophersProblem
timeout 30 ./diningPhilosophersProblem

# Q2 - Bakery, mutex only
gcc -Wall bakery_mutex.c -lpthread -o bakery_mutex
timeout 30 ./bakery_mutex          # served orders are written to orders_served_mutex.txt

# Q3 - Fair RW lock
gcc -Wall -Wextra -fsanitize=thread -g -pthread rwlock.c rwtest.c -o rwtest
timeout 15 ./rwtest || echo "FAIL: deadlock or timeout"

# Q3 experiments (reader concurrency + writer starvation)
gcc -Wall -pthread rwlock.c rwexp.c -o rwexp_fair
gcc -Wall -pthread rwlock_readerpref.c rwexp.c -o rwexp_readerpref
./rwexp_fair 5 0          # 5 readers, 0 writers -> prints max readers inside at once
./rwexp_fair 20 1         # 20 readers, 1 writer -> prints writer wait time
./rwexp_readerpref 20 1
```

## Q1 – Dining Philosophers (diningPhilosophersProblem.c)

5 philosopher threads each think, get hungry, eat and put the forks back, 5 times.
The shared `state[]` array (THINKING / HUNGRY / EATING) is protected by one mutex `mtx`.
Each philosopher has its own semaphore `s[i]` that starts at 0.

- `take_forks(i)`: lock, mark HUNGRY, call `test(i)`, unlock, then `sem_wait(&s[i])`.
- `test(i)`: if `i` is hungry and neither neighbour is eating, mark `i` EATING and `sem_post(&s[i])`.
- `put_forks(i)`: lock, mark THINKING, call `test()` for both neighbours, unlock.

A philosopher only starts eating when both neighbours are not eating, so two neighbours never eat at
the same time. Nobody holds one fork while waiting for the other, so there is no deadlock.

## Q2 – Bakery counter, mutex only (bakery_mutex.c)

2 cashier threads (producers) put 15 orders each into a circular queue of size 10.
1 barista thread (consumer) takes 30 orders, "prepares" them with `usleep`, and writes them to
`orders_served_mutex.txt`.

One mutex `mtx` protects `queue[]`, `head`, `tail`, `count` and `next_order_id`.
There are no condition variables. When the queue is full (cashier) or empty (barista), the thread
busy-waits: unlock, `sched_yield()`, lock again, check again.
Nobody sleeps while holding the mutex (the barista unlocks before preparing the drink).

## Q3 – Fair (FIFO) Reader-Writer lock (rwlock.h, rwlock.c, rwtest.c)

The lock uses one mutex, one condition variable and a FIFO queue that remembers the order of
requests (READER or WRITER).

- Read lock: join the queue, wait until no writer is active, no writer is waiting and the front of the queue is a reader, leave the queue, `active_readers++`.
- Write lock: `waiting_writers++`, join the queue, wait until no writer and no reader is active and the front is a writer, `waiting_writers--`, leave the queue, `writer_active = 1`.
- Unlock: update the counters; if the front of the queue is a writer `signal`, if it is a reader `broadcast`.

Because requests are served in arrival order, neither readers nor writers can starve.
Readers that are next to each other in the queue all get in together.

`rwtest.c` starts 5 readers and 2 writers (100 iterations each) and checks that `shared_data == 200`.
`rwlock_readerpref.c` is the copy of `rwlock.c` with the `waiting_writers == 0` check removed (starvation experiment), and `rwexp.c` is the experiment program.

Note: the given `rwlock.c` only declares `q_push`, `q_front`, `q_pop`, and `rwlock_destroy` is not written anywhere, so these must be provided for the Q3 program to link.
