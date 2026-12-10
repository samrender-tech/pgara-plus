// Bitwise and shift operators: popcount and a djb2-style hash.
// python3 -m pgara run examples/bitwise.mc -i "12 10"
int popcount(int x) {
    int c = 0;
    while (x != 0) { c += x & 1; x = (x >> 1) & 2147483647; }
    return c;
}
int main() {
    int a = input();
    int b = input();
    print(a & b); print(a | b); print(a ^ b); print(~a);
    print(a << 3); print(-a >> 2); print(1 << 31);
    print(a & b == b);          // == binds tighter than &
    print(1 + 2 << 3);          // + binds tighter than <<
    print(popcount(a) + popcount(-1));
    int h = 5381; int i = 0;
    for (i = 0; i < 20; i++) { h = ((h << 5) + h) ^ (i * b); }
    print(h);
    return 0;
}
