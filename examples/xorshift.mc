// Xorshift32 pseudo-random generator and a bit-reversal routine.
// A tight loop of shifts and xors: a good stress test for register pressure.
//   python3 -m pgara compare examples/xorshift.mc --train "1000 7" --test "5000 7" --k-list "3 4 6"

int state;

int next() {
    int x = state;
    x = x ^ (x << 13);
    x = x ^ ((x >> 17) & 32767);      // logical shift right of a 32-bit value
    x = x ^ (x << 5);
    state = x;
    return x;
}

int reverse_bits(int v) {
    int r = 0;
    int i;
    for (i = 0; i < 32; i++) {
        r = (r << 1) | (v & 1);
        v = v >> 1;
    }
    return r;
}

int main() {
    int n = input();
    int seed = input();
    int i;
    int acc = 0;
    int ones = 0;
    int buckets[8];
    for (i = 0; i < 8; i++) buckets[i] = 0;
    state = seed;
    for (i = 0; i < n; i++) {
        int x = next();
        acc = acc ^ x;
        buckets[x & 7] += 1;
        if ((x & 1023) == 0) {        // rare branch: about 1 in 1024
            ones += 1;
            acc = acc + reverse_bits(x);
        }
    }
    print(acc);
    print(ones);
    for (i = 0; i < 8; i++) print(buckets[i]);
    return 0;
}
