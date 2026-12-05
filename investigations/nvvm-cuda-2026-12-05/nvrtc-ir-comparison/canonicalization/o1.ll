; ModuleID = 'C:\Users\jvepsalainen\github\jvepsalainen-nv\slang-nvvm-comparison\build\investigation\attribution\registers_48\input.ll'
source_filename = "slang-direct-nvvm"
target datalayout = "e-p:64:64:64-i1:8:8-i8:8:8-i16:16:16-i32:32:32-i64:64:64-i128:128:128-f32:32:32-f64:64:64-v16:16:16-v32:32:32-v64:64:64-v128:128:128-n16:32:64"
target triple = "nvptx64-nvidia-cuda"

@SLANG_globalParams = local_unnamed_addr addrspace(4) global { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } undef, align 8

; Function Attrs: nofree nosync nounwind
define void @computeMain() local_unnamed_addr #0 {
entry:
  %slangLocal = alloca [48 x float], align 4
  %0 = call fastcc i32 @__slang_nvvm_internal_0()
  %1 = call fastcc i32 @__slang_nvvm_internal_1()
  %2 = insertelement <3 x i32> undef, i32 %0, i64 0
  %3 = insertelement <3 x i32> %2, i32 %1, i64 1
  %4 = call fastcc i32 @__slang_nvvm_internal_3()
  %5 = call fastcc i32 @__slang_nvvm_internal_4()
  %6 = insertelement <3 x i32> undef, i32 %4, i64 0
  %7 = insertelement <3 x i32> %6, i32 %5, i64 1
  %8 = call fastcc i32 @__slang_nvvm_internal_6()
  %9 = call fastcc i32 @__slang_nvvm_internal_7()
  %10 = insertelement <3 x i32> undef, i32 %8, i64 0
  %11 = insertelement <3 x i32> %10, i32 %9, i64 1
  %12 = mul <3 x i32> %11, %7
  %13 = add <3 x i32> %12, %3
  %14 = extractelement <3 x i32> %13, i64 0
  %15 = extractelement <3 x i32> %13, i64 1
  %16 = load { i32, i32 } addrspace(1)*, { i32, i32 } addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 2), align 8, !invariant.load !2
  %17 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %16, i64 0, i32 1
  %18 = load i32, i32 addrspace(1)* %17, align 4, !invariant.load !2
  %19 = mul i32 %15, %18
  %20 = add i32 %19, %14
  %21 = getelementptr inbounds { i32, i32 }, { i32, i32 } addrspace(1)* %16, i64 0, i32 0
  %22 = load i32, i32 addrspace(1)* %21, align 4, !invariant.load !2
  %.not = icmp ult i32 %20, %22
  br i1 %.not, label %block3.preheader, label %common.ret

block3.preheader:                                 ; preds = %entry
  %.unpack3 = load float addrspace(1)*, float addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 0, i32 0), align 8
  br label %block4

common.ret:                                       ; preds = %entry, %block12
  ret void

block4:                                           ; preds = %block3.preheader, %block4
  %indvars.iv = phi i64 [ 0, %block3.preheader ], [ %indvars.iv.next, %block4 ]
  %23 = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %indvars.iv
  %24 = trunc i64 %indvars.iv to i32
  %25 = mul i32 %24, 17
  %26 = add i32 %25, %20
  %27 = urem i32 %26, %22
  %28 = sext i32 %27 to i64
  %29 = getelementptr float, float addrspace(1)* %.unpack3, i64 %28
  %30 = load float, float addrspace(1)* %29, align 4, !invariant.load !2
  %31 = trunc i64 %indvars.iv to i32
  %32 = uitofp i32 %31 to float
  %33 = fmul float %32, 0x3F50624DE0000000
  %34 = fadd float %33, %30
  store float %34, float* %23, align 4
  %indvars.iv.next = add nuw nsw i64 %indvars.iv, 1
  %exitcond5.not = icmp eq i64 %indvars.iv.next, 48
  br i1 %exitcond5.not, label %block9, label %block4

block9:                                           ; preds = %block4, %block9
  %35 = phi float [ %51, %block9 ], [ 0.000000e+00, %block4 ]
  %36 = phi i32 [ %52, %block9 ], [ 0, %block4 ]
  %37 = mul nuw nsw i32 %36, 7
  %38 = add i32 %37, %20
  %39 = urem i32 %38, 48
  %40 = add nuw nsw i32 %39, 3
  %41 = urem i32 %40, 48
  %42 = zext i32 %39 to i64
  %43 = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %42
  %44 = load float, float* %43, align 4
  %45 = fmul float %44, 0x3FED1EB860000000
  %46 = zext i32 %41 to i64
  %47 = getelementptr [48 x float], [48 x float]* %slangLocal, i64 0, i64 %46
  %48 = load float, float* %47, align 4
  %49 = fmul float %48, 0x3FB1EB8520000000
  %50 = fadd float %45, %49
  store float %50, float* %43, align 4
  %51 = fadd float %35, %50
  %52 = add nuw nsw i32 %36, 1
  %exitcond.not = icmp eq i32 %52, 96
  br i1 %exitcond.not, label %block12, label %block9

block12:                                          ; preds = %block9
  %.unpack = load float addrspace(1)*, float addrspace(1)* addrspace(4)* getelementptr inbounds ({ { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* }, { { float addrspace(1)*, i64 }, { float addrspace(1)*, i64 }, { i32, i32 } addrspace(1)* } addrspace(4)* @SLANG_globalParams, i64 0, i32 1, i32 0), align 8
  %53 = sext i32 %20 to i64
  %54 = getelementptr float, float addrspace(1)* %.unpack, i64 %53
  %55 = fdiv float %51, 9.600000e+01
  store float %55, float addrspace(1)* %54, align 4
  br label %common.ret
}

; Function Attrs: mustprogress nofree nosync nounwind readnone willreturn
define internal fastcc i32 @__slang_nvvm_internal_0() unnamed_addr #1 {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.tid.x()
  ret i32 %0
}

; Function Attrs: mustprogress nofree nosync nounwind readnone willreturn
define internal fastcc i32 @__slang_nvvm_internal_1() unnamed_addr #1 {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.tid.y()
  ret i32 %0
}

; Function Attrs: mustprogress nofree nosync nounwind readnone willreturn
define internal fastcc i32 @__slang_nvvm_internal_3() unnamed_addr #1 {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.x()
  ret i32 %0
}

; Function Attrs: mustprogress nofree nosync nounwind readnone willreturn
define internal fastcc i32 @__slang_nvvm_internal_4() unnamed_addr #1 {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ctaid.y()
  ret i32 %0
}

; Function Attrs: mustprogress nofree nosync nounwind readnone willreturn
define internal fastcc i32 @__slang_nvvm_internal_6() unnamed_addr #1 {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ntid.x()
  ret i32 %0
}

; Function Attrs: mustprogress nofree nosync nounwind readnone willreturn
define internal fastcc i32 @__slang_nvvm_internal_7() unnamed_addr #1 {
entry:
  %0 = call i32 @llvm.nvvm.read.ptx.sreg.ntid.y()
  ret i32 %0
}

; Function Attrs: nofree nosync nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.tid.x() #2

; Function Attrs: nofree nosync nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.tid.y() #2

; Function Attrs: nofree nosync nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.x() #2

; Function Attrs: nofree nosync nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ctaid.y() #2

; Function Attrs: nofree nosync nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.x() #2

; Function Attrs: nofree nosync nounwind readnone speculatable
declare i32 @llvm.nvvm.read.ptx.sreg.ntid.y() #2

attributes #0 = { nofree nosync nounwind }
attributes #1 = { mustprogress nofree nosync nounwind readnone willreturn }
attributes #2 = { nofree nosync nounwind readnone speculatable }

!nvvmir.version = !{!0}
!nvvm.annotations = !{!1}

!0 = !{i32 2, i32 0}
!1 = !{void ()* @computeMain, !"kernel", i32 1}
!2 = !{}
