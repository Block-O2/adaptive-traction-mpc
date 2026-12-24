// C2. Add a physical load to the human alone, outside of cuff sensor readings.
 const double z=(d->time-1.005-@start_s)/@width_s;
 if(z>0. && z<1.) {
    const double s=std::sin(3.141592653589793*z);
    const double ext[3]={0.,0.,-@push_N*s*s};
    mj_applyFT(m,d,ext,nullptr,d->site_xpos+hs*3,m->site_bodyid[hs],d->qfrc_applied);
 }
