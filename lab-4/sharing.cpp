#include <array>
#include <atomic>
#include <barrier>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <algorithm>
#include <functional>
#include <pthread.h>
#include <sched.h>
#include <stdexcept>
#include <string>
#include <system_error>
#include <thread>

#ifndef CACHE_LINE_BYTES
#define CACHE_LINE_BYTES 64
#endif

constexpr std::size_t line = CACHE_LINE_BYTES;
using Counter = std::atomic<std::uint64_t>;
struct alignas(line) Adjacent { Counter a{0}, b{0}; };
struct alignas(line) Separate { Counter value{0}; };
static_assert(Counter::is_always_lock_free && offsetof(Adjacent, b) == 8);
static_assert(sizeof(Separate) == line);

struct Placement { int first, last; };
using Clock = std::chrono::steady_clock;

void measure(const char* mode, Counter& a, Counter& b, std::array<int, 2> cpus,
             std::uint64_t count, int run) {
    a.store(0);
    b.store(0);
    Clock::time_point start;
    std::barrier gate(2, [&]() noexcept { start = Clock::now(); });
    std::array<Placement, 2> placement{};
    std::array<Clock::time_point, 2> ends;
    auto worker = [&](int id, Counter& counter) {
        cpu_set_t mask;
        CPU_ZERO(&mask);
        CPU_SET(cpus[id], &mask);
        if (int err = pthread_setaffinity_np(pthread_self(), sizeof(mask), &mask)) {
            std::cerr << "affinity: " << std::generic_category().message(err) << '\n';
            std::exit(2);
        }
        placement[id].first = sched_getcpu();
        gate.arrive_and_wait();
        for (std::uint64_t i = 0; i < count; ++i)
            counter.fetch_add(1, std::memory_order_relaxed);
        ends[id] = Clock::now();
        placement[id].last = sched_getcpu();
    };
    std::thread first(worker, 0, std::ref(a)), second(worker, 1, std::ref(b));
    first.join();
    second.join();
    if (a.load() != count || b.load() != count) throw std::runtime_error("counter mismatch");
    for (int i = 0; i < 2; ++i)
        if (placement[i].first != cpus[i] || placement[i].last != cpus[i])
            throw std::runtime_error("CPU mismatch");
    double ms = std::chrono::duration<double, std::milli>(std::max(ends[0], ends[1]) - start).count();
    std::cout << mode << ',' << run << ',' << ms << ',' << placement[0].first << ','
              << placement[0].last << ',' << placement[1].first << ',' << placement[1].last
              << ',' << &a << ',' << &b << '\n';
}

int main(int argc, char** argv) try {
    if (argc != 4) throw std::invalid_argument("usage: sharing both|adjacent|padded cpu0 cpu1");
    std::string mode(argv[1]);
    if (mode != "both" && mode != "adjacent" && mode != "padded")
        throw std::invalid_argument("unknown mode");
    std::array<int,2> cpus{std::stoi(argv[2]), std::stoi(argv[3])};
    for (int cpu : cpus) if (cpu < 0 || cpu >= CPU_SETSIZE) throw std::out_of_range("CPU");
    if (cpus[0] == cpus[1]) throw std::invalid_argument("choose two different CPUs");
    static Adjacent adjacent;
    static Separate separate[2];
    auto sample = [&](bool padded, int run) {
        constexpr std::uint64_t count = 100'000'000;
        if (padded) measure("padded", separate[0].value, separate[1].value, cpus, count, run);
        else measure("adjacent", adjacent.a, adjacent.b, cpus, count, run);
    };
    std::cout << "mode,run,ms,cpu0_start,cpu0_end,cpu1_start,cpu1_end,addr0,addr1\n"
              << std::fixed << std::setprecision(3);
    for (int i = 1; i <= 5; ++i) {
        if (mode == "both") { sample(i % 2 == 0, i); sample(i % 2 != 0, i); }
        else sample(mode == "padded", i);
    }
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
