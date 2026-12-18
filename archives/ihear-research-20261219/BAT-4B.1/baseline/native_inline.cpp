// One caller, no background span executor. Preserve the handle so that
// admission, aborts, and host-side join checks follow exactly the same paths.
// Start only when the caller has returned the leased data. "open" is not a
// command: the only command being integrated is the current applied parent.
struct Lane { Span* job=nullptr; };
extern "C" Lane* open_span(int){try{return new Lane();}catch(...){return nullptr;}}
extern "C" int one_span(Lane* l,Span* a){
    if(!l||!a||l->job)return 0;
    l->job=a;
    return 1;
}
extern "C" void join_span(Lane* l){
    if(l->job) { execute_span(l->job); l->job=nullptr; }
}
extern "C" int join_with_port(Lane* l,Span* a,Port* x){
    if(!x||l->job!=a)return 0;
    join_span(l);
    load_image(a,x,0);
    return 1;
}
extern "C" int arm_if_working(Lane*,Span*,Port*){return -1;}
extern "C" void close_span(Lane* l){delete l;}
