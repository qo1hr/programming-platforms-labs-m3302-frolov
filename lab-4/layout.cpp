#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>

struct Mixed { char a; int b; char c; double d; short e; };
struct __attribute__((packed)) Packed { char a; int b; char c; double d; short e; };

template<class T>
void layout(const char* name) {
    std::cout << name << " size=" << sizeof(T) << " align=" << alignof(T)
              << " offsets=" << offsetof(T,a) << ',' << offsetof(T,b) << ','
              << offsetof(T,c) << ',' << offsetof(T,d) << ',' << offsetof(T,e) << '\n';
}

struct Particle {
    float x, y, z, vx, vy, vz;
    std::uint32_t color;
};

struct Columns {
    std::vector<float> x, y, z, vx, vy, vz;
    std::vector<std::uint32_t> color;
    explicit Columns(std::size_t n) : x(n), y(n), z(n), vx(n), vy(n), vz(n), color(n) {}
};

void step(std::vector<Particle>& particles) {
    for (auto& p : particles) {
        p.x += p.vx;
        p.y += p.vy;
        p.z += p.vz;
    }
}

void step(Columns& p) {
    for (std::size_t i = 0; i < p.x.size(); ++i) {
        p.x[i] += p.vx[i];
        p.y[i] += p.vy[i];
        p.z[i] += p.vz[i];
    }
}

template<class T>
double measure(T& data) {
    auto start = std::chrono::steady_clock::now();
    step(data);
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count();
}

int main() {
    layout<Mixed>("Mixed");
    layout<Packed>("Packed");
    Packed sample{};
    const double* address = &sample.d;
    std::cout << "packed base=" << &sample << " field=" << address
              << " particle size=" << sizeof(Particle) << '\n';

    constexpr std::size_t n = 10'000'000;
    std::vector<Particle> aos(n);
    Columns soa(n);
    for (std::size_t i = 0; i < n; ++i) {
        float v = static_cast<float>(i % 31);
        aos[i] = {v, 2*v, -v, 0.25f, -0.5f, 1.0f, std::uint32_t(i)};
        const auto& p = aos[i];
        soa.x[i] = p.x; soa.y[i] = p.y; soa.z[i] = p.z;
        soa.vx[i] = p.vx; soa.vy[i] = p.vy; soa.vz[i] = p.vz;
        soa.color[i] = p.color;
    }
    step(aos);
    step(soa);
    std::cout << "run,aos_ms,soa_ms,checksum\n" << std::fixed << std::setprecision(3);
    for (int run = 1; run <= 5; ++run) {
        double a, s;
        if (run % 2) { a = measure(aos); s = measure(soa); }
        else { s = measure(soa); a = measure(aos); }
        double checksum = 0;
        for (std::size_t i = 0; i < n; ++i) {
            const auto& p = aos[i];
            if (p.x != soa.x[i] || p.y != soa.y[i] || p.z != soa.z[i])
                throw std::runtime_error("coordinate mismatch");
            checksum += p.x + p.y + p.z;
        }
        std::cout << run << ',' << a << ',' << s << ',' << checksum << '\n';
    }
}
