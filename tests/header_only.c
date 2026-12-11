/* header_only.c -- libedger.h compiles alone (strict C99) and its names link. */
#include "libedger.h"

int main(void)
{
    double x[3] = {1.0, 2.0, 4.0}, y[3];
    rshim_init();
    edger_log2(x, 3, y);
    return !(y[0] == 0.0 && y[1] == 1.0 && y[2] == 2.0);
}
