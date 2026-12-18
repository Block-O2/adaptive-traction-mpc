// Binary64 interval fast path for the frozen registered clearance expressions.
// Compile without fast-math or contraction. Difficult boxes use the original
// 50-decimal interval implementation in Python.
#include <algorithm>
#include <cmath>
#include <limits>

struct I { double l, h; I(double x=0):l(x),h(x){} I(double a,double b):l(a),h(b){} };
static double down(double x){return std::nextafter(x,-INFINITY);}
static double up(double x){return std::nextafter(x,INFINITY);}
static I operator+(I a,I b){return {down(a.l+b.l),up(a.h+b.h)};}
static I operator-(I a,I b){return {down(a.l-b.h),up(a.h-b.l)};}
static I operator*(I a,I b){
    double s[]={a.l*b.l,a.l*b.h,a.h*b.l,a.h*b.h};
    return {down(*std::min_element(s,s+4)),up(*std::max_element(s,s+4))};
}
static I minimum(I a,I b){return {std::min(a.l,b.l),std::min(a.h,b.h)};}
static I at(double x,bool sine){
    I term=sine?x:1.,sum=term, sq=I(0)-I(x)*I(x);
    for(int k=sine?3:2;k<=26;k+=2){
        double inv=1./(k*(k-1));
        term=term*sq*I(down(inv),up(inv));
        sum=sum+term;
    }
    // Taylor through degree 25 (sin) or 26 (cos); 3.1^26/26! < 2e-14.
    return sum+I(-1e-12,1e-12);
}
static I trig(I x,bool sine){
    I a=at(x.l,sine),b=at(x.h,sine);
    I v(std::min(a.l,b.l),std::max(a.h,b.h));
    if(sine){
        if(x.l<=1.570797 && x.h>=1.570796)v.h=1.;
        if(x.l<=-1.570796 && x.h>=-1.570797)v.l=-1.;
    } else if(x.l<=0. && x.h>=0.)v.h=1.;
    return v;
}
static I gap(I a,I b,I axis,double radius,double bed){
    double near=axis.l*axis.h<=0?0.:std::min(std::abs(axis.l),std::abs(axis.h));
    double far=std::max(std::abs(axis.l),std::abs(axis.h));
    I r(down(std::sqrt(std::max(0.,down(1.-up(far*far))))),
        up(std::sqrt(std::max(0.,up(1.-down(near*near))))));
    return minimum(a,b)-I(radius)*r-I(bed);
}
extern "C" int prove44(const double* c,double ql,double qh,double kl,double kh,double floor){
    I q(ql,qh),phi=q-I(kl,kh);
    if(!(ql>=-3.1 && qh<=3.1 && phi.l>=-3.1 && phi.h<=3.1))return 0;
    I co=trig(phi,false),si=trig(phi,true);
    I thigh=trig(q,false)*I(c[0])+trig(q,true)*I(c[1]);
    I sh=co*I(c[0])+si*I(c[1]);
    I hip(c[2],c[3]),knee=hip+I(c[4])*thigh,ankle=knee+I(c[5])*sh;
    I cuff=knee+I(c[6])*sh+I(c[7]);
    I prox=(ql>=0. && qh<=3.1 && std::abs(c[0])<1e-9 && c[1]>0.)
          ? I(c[8]):minimum(hip,knee)-I(c[9])-I(c[10]);
    I distal=minimum(knee,ankle)-I(c[11])-I(c[10])-I(c[12]);
    I sleeve=I(c[13])*sh,bar=I(c[14])*sh*I(.5);
    I ez=sh*I(c[16],c[17])+I(c[18],c[19])*I(c[20],c[21])
         +(I(0)-si*I(c[0])+co*I(c[1]))*I(c[22],c[23]);
    I flange=cuff-ez;
    I adapter=gap(flange,flange+I(c[24],c[25])*ez,ez*I(c[26],c[27]),.018,c[10]);
    I margins[]={prox,distal,gap(cuff-sleeve,cuff+sleeve,sh,c[15],c[10]),
                 gap(cuff-bar,cuff+bar,sh,c[28],c[10]),adapter};
    bool proved=true;
    for(I m:margins){
        if(!std::isfinite(m.l)||!std::isfinite(m.h))return 0;
        if(m.h<floor)return -1;
        proved=proved && m.l>=floor;
    }
    return proved?1:0;
}
