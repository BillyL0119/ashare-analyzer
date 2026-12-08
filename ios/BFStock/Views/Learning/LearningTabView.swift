import SwiftUI

struct LearningTabView: View {
    @StateObject private var vm = LearningViewModel()
    @ObservedObject private var progress = LearningProgressStore.shared

    private let examLabels: [String: String] = [
        "alevel":   "A-Level",
        "igcse":    "IGCSE",
        "ap_macro": "AP Macro",
        "ap_micro": "AP Micro",
        "ib":       "IB",
        "stocks":   L("股票入门"),
    ]

    private let examOrder = ["stocks", "alevel", "igcse", "ap_macro", "ap_micro", "ib"]

    var body: some View {
        NavigationStack {
            // The list is the screen's own scroll view, so the large title folds away as it scrolls. With the
            // course chips stacked above it in a VStack the title never folded, and title plus chips kept more
            // than a third of the screen. The chips are now the list's pinned header and stay in reach.
            // (A top safeAreaInset also pins them, but on iOS 27 the large title is then not drawn at all.)
            Group {
                if vm.isLoading && vm.curricula.isEmpty {
                    ProgressView(L("loading"))
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                } else if let err = vm.error, vm.curricula.isEmpty {
                    ErrorRetryView(message: err) { Task { await vm.load() } }
                } else if let curriculum = vm.selected {
                    curriculumList(curriculum)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(DS.bg.ignoresSafeArea())
            .navigationTitle("tab.learning")
        }
        .task { await vm.load() }
    }

    // MARK: - Exam Picker

    private var examPicker: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(examOrder, id: \.self) { key in
                    let label = examLabels[key] ?? key
                    let isSelected = vm.selectedKey == key
                    Button {
                        withAnimation(.easeInOut(duration: 0.15)) {
                            vm.selectedKey = key
                        }
                    } label: {
                        Text(label)
                            .font(.subheadline.weight(isSelected ? .semibold : .regular))
                            .padding(.horizontal, 16)
                            .padding(.vertical, 8)
                            .background(isSelected ? DS.accentFill : DS.surfaceHi, in: Capsule())
                            .foregroundStyle(isSelected ? Color.white : Color.primary)
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.horizontal)
        }
        .sensoryFeedback(.selection, trigger: vm.selectedKey)
    }

    // MARK: - Topic List

    @ViewBuilder
    private func curriculumList(_ curriculum: Curriculum) -> some View {
        ScrollView {
            // The course chips are the list's pinned header: they stay under the bar while the list scrolls
            LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
              Section {
                LazyVStack(alignment: .leading, spacing: 22) {
                DailyKnowledgeCard()
                VStack(spacing: 10) {
                    featureLink(icon: "chart.xyaxis.line", title: DL("title"), subtitle: DL("cardApp")) { DiagramLabView() }
                    featureLink(icon: "building.columns", title: GV("title"), subtitle: GV("card")) { GovernorView() }
                }
                progressCard(curriculum)
                if let papers = curriculum.papers, !papers.isEmpty {
                    ForEach(papers) { paper in
                        VStack(alignment: .leading, spacing: 10) {
                            SectionHeader(paper.title) {
                                Text("\(progress.count(exam: curriculum.key, topics: paper.topics))/\(paper.topics.count)")
                                    .font(.system(.caption).weight(.semibold))
                                    .monospacedDigit()
                                    .foregroundStyle(.secondary)
                            }
                            topicCard(paper.topics, exam: curriculum.key, course: curriculum.allTopics)
                        }
                    }
                } else {
                    topicCard(curriculum.allTopics, exam: curriculum.key, course: curriculum.allTopics)
                }
                NavigationLink(destination: UniversitiesView()) {
                    HStack(spacing: 12) {
                        Image(systemName: "graduationcap")
                            .font(.title3).foregroundStyle(DS.accent)
                            .frame(width: 44, height: 44)
                            .background(DS.surfaceHi, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                        VStack(alignment: .leading, spacing: 2) {
                            Text("全球商学院指南").font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                            Text("QS 商科排名前 150 + 100 多所商学院的学费与申请要求")
                                .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                        }
                        Spacer(minLength: 4)
                        Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                    }
                    .padding(14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(DS.surface, in: RoundedRectangle(cornerRadius: DS.tileRadius + 2, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: DS.tileRadius + 2, style: .continuous).strokeBorder(DS.stroke))
                }
                .buttonStyle(.plain)
                NavigationLink(destination: CareerGuideView()) {
                    HStack(spacing: 12) {
                        Image(systemName: "briefcase")
                            .font(.title3).foregroundStyle(DS.accent)
                            .frame(width: 44, height: 44)
                            .background(DS.surfaceHi, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                        VStack(alignment: .leading, spacing: 2) {
                            Text("求职指南").font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                            Text("对比 8 条职业路径的薪酬与工时，查看 70 多家机构，还能模拟面试")
                                .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                        }
                        Spacer(minLength: 4)
                        Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
                    }
                    .padding(14)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(DS.surface, in: RoundedRectangle(cornerRadius: DS.tileRadius + 2, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: DS.tileRadius + 2, style: .continuous).strokeBorder(DS.stroke))
                }
                .buttonStyle(.plain)
                }
                .padding(.top, 4)
              } header: {
                examPicker
                    .padding(.vertical, 8)
                    .padding(.horizontal, -16)          // the chips scroll edge to edge, past the list's side margin
                    // Opaque out to both screen edges and up behind the bar: the rows scrolling away showed
                    // through above the chips (the bar is glass) and their shadows in the side margins
                    .background { DS.bg.padding(.horizontal, -16).padding(.top, -200) }
              }
            }
            .padding(.horizontal, 16)
            .padding(.bottom, 24)
        }
    }

    /// The diagram lab and the Fed chair game
    private func featureLink<D: View>(icon: String, title: String, subtitle: String, @ViewBuilder destination: () -> D) -> some View {
        NavigationLink(destination: destination()) {
            HStack(spacing: 12) {
                Image(systemName: icon)
                    .font(.system(size: 20, weight: .regular))
                    .foregroundStyle(DS.accent)
                    .frame(width: 44, height: 44)
                    .background(DS.surfaceHi, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(.primary)
                    Text(subtitle)
                        .font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 4)
                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(.tertiary)
            }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(DS.surface, in: RoundedRectangle(cornerRadius: DS.tileRadius + 2, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: DS.tileRadius + 2, style: .continuous).strokeBorder(DS.stroke))
        }
        .buttonStyle(.plain)
    }

    private func progressCard(_ curriculum: Curriculum) -> some View {
        let all = curriculum.allTopics
        let done = progress.count(exam: curriculum.key, topics: all)
        let total = max(all.count, 1)
        let fraction = Double(done) / Double(total)
        return VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .firstTextBaseline) {
                Text("学习进度")
                    .font(.subheadline.weight(.semibold))
                Spacer()
                Text("\(done)/\(all.count) 已学完")
                    .font(.system(.caption).weight(.semibold))
                    .monospacedDigit()
                    .foregroundStyle(.secondary)
                    .contentTransition(.numericText(value: Double(done)))
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(DS.surfaceHi)
                    Capsule().fill(DS.accentFill)
                        .frame(width: max(geo.size.width * fraction, done > 0 ? 8 : 0))
                }
            }
            .frame(height: 8)
            .animation(.snappy(duration: 0.4), value: done)
        }
        .card()
    }

    private func topicCard(_ topics: [TopicSummary], exam: String, course: [TopicSummary]) -> some View {
        VStack(spacing: 0) {
            ForEach(Array(topics.enumerated()), id: \.element.id) { idx, topic in
                NavigationLink(destination: TopicDetailView(
                    exam: exam, topicID: topic.topicID, topicTitle: topic.title, course: course
                )) {
                    TopicRow(topic: topic, done: progress.isDone(exam, topic.topicID))
                        .padding(.horizontal, 16)
                        .padding(.vertical, 12)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                if idx < topics.count - 1 { RowDivider() }
            }
        }
        .card(padding: 0)
    }
}

private struct TopicRow: View {
    let topic: TopicSummary
    var done = false

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: done ? "checkmark.circle.fill" : "circle")
                .font(.title3)
                .foregroundStyle(done ? DS.good : Color.secondary.opacity(0.4))
            VStack(alignment: .leading, spacing: 4) {
                Text(topic.title)
                    .font(.subheadline.weight(.medium))
                    .multilineTextAlignment(.leading)
                if let sections = topic.sectionCount {
                    Text(L("%lld 个章节", sections))
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
            Spacer(minLength: 8)
            if let time = topic.estimatedTime {
                Text(studyMinutes(time))
                    .font(.system(.caption2).weight(.medium))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(DS.surfaceHi, in: Capsule())
                    .foregroundStyle(.secondary)
            }
            Image(systemName: "chevron.right")
                .font(.footnote.weight(.semibold))
                .foregroundStyle(.tertiary)
        }
    }
}
