/* Free-standing RV32I smoke test used to rehearse compiling fresh C. */
int main(void)
{
    volatile unsigned limit = 6;
    unsigned total = 0;
    for (unsigned i = 1; i <= limit; ++i)
        total += i;
    return total == 21;
}
