"""
RAG 分块系统 - 辅助工具脚本
用于数据管理、导出、统计等操作
"""

import json
import sys
from pathlib import Path
from datetime import datetime
import argparse
from collections import defaultdict

STORAGE_DIR = Path("chunks_storage")


# ============ 数据统计 ============
def analyze_storage():
    """分析存储使用情况"""
    print("\n📊 存储分析报告")
    print("=" * 60)

    index_file = STORAGE_DIR / "chunk_metadata.json"
    if not index_file.exists():
        print("❌ 没有找到数据文件")
        return

    with open(index_file, 'r', encoding='utf-8') as f:
        index_data = json.load(f)

    doc_index_file = STORAGE_DIR / "document_index.json"
    with open(doc_index_file, 'r', encoding='utf-8') as f:
        doc_index = json.load(f)

    # 统计信息
    total_docs = len(doc_index.get('documents', {}))
    total_chunks = index_data.get('total_chunks', 0)

    # 计算文件大小
    total_size = sum(f.stat().st_size for f in STORAGE_DIR.glob('*.json')) / (1024 * 1024)

    print(f"📁 文档总数: {total_docs}")
    print(f"📦 分块总数: {total_chunks}")
    print(f"💾 存储大小: {total_size:.2f} MB")
    print(f"📈 平均分块大小: {(total_size * 1024) / total_chunks:.1f} KB")

    # 按文档统计
    print("\n📋 文档详情：")
    print("-" * 60)

    for doc_name, doc_info in doc_index.get('documents', {}).items():
        chunks_count = doc_info['total_chunks']
        created = doc_info['created_at']
        print(f"  {doc_name}")
        print(f"    分块数: {chunks_count}")
        print(f"    创建时间: {created}")
        print()


# ============ 导出分块 ============
def export_chunks(document_id, output_format="csv"):
    """导出分块到不同格式"""
    print(f"\n📤 导出分块")
    print(f"格式: {output_format}")

    index_file = STORAGE_DIR / "chunk_metadata.json"
    with open(index_file, 'r', encoding='utf-8') as f:
        index_data = json.load(f)

    if document_id not in index_data['chunks']:
        print(f"❌ 文档不存在: {document_id}")
        return

    storage_file = index_data['chunks'][document_id]['storage_file']
    chunks_file = STORAGE_DIR / storage_file

    with open(chunks_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    chunks = data['chunks']
    doc_name = data['document_name']

    if output_format == "json":
        output_path = Path(f"export_{doc_name}.json")
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(chunks, f, ensure_ascii=False, indent=2)
        print(f"✅ 已导出: {output_path}")

    elif output_format == "csv":
        import csv
        output_path = Path(f"export_{doc_name}.csv")
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=[
                'chunk_index', 'content', 'tokens_count', 'created_at'
            ])
            writer.writeheader()
            for chunk in chunks:
                writer.writerow({
                    'chunk_index': chunk['chunk_index'],
                    'content': chunk['content'][:100],  # 前 100 字
                    'tokens_count': chunk['tokens_count'],
                    'created_at': chunk['created_at']
                })
        print(f"✅ 已导出: {output_path}")

    elif output_format == "txt":
        output_path = Path(f"export_{doc_name}.txt")
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(f"文档: {doc_name}\n")
            f.write(f"分块总数: {len(chunks)}\n")
            f.write(f"导出时间: {datetime.now().isoformat()}\n")
            f.write("=" * 80 + "\n\n")

            for chunk in chunks:
                f.write(f"--- 分块 #{chunk['chunk_index']} ---\n")
                f.write(f"字符数: {chunk['tokens_count']}\n")
                f.write(f"创建时间: {chunk['created_at']}\n")
                f.write(chunk['content'])
                f.write("\n\n")

        print(f"✅ 已导出: {output_path}")


# ============ 清理空间 ============
def cleanup_old_chunks(days=30):
    """删除 N 天前的分块"""
    from datetime import datetime, timedelta

    print(f"\n🧹 清理 {days} 天前的分块")

    index_file = STORAGE_DIR / "chunk_metadata.json"
    with open(index_file, 'r', encoding='utf-8') as f:
        index_data = json.load(f)

    cutoff_date = datetime.now() - timedelta(days=days)
    deleted_count = 0

    for doc_id, doc_info in list(index_data['chunks'].items()):
        created_at = datetime.fromisoformat(doc_info['metadata']['created_at'])

        if created_at < cutoff_date:
            storage_file = doc_info['storage_file']
            storage_path = STORAGE_DIR / storage_file

            if storage_path.exists():
                storage_path.unlink()
                print(f"  ✓ 删除: {storage_file}")
                deleted_count += 1

            del index_data['chunks'][doc_id]

    if deleted_count > 0:
        with open(index_file, 'w', encoding='utf-8') as f:
            json.dump(index_data, f, ensure_ascii=False, indent=2)
        print(f"\n✅ 已删除 {deleted_count} 个分块")
    else:
        print("✅ 没有需要删除的分块")


# ============ 搜索和统计 ============
def search_text(keyword):
    """搜索文本内容"""
    print(f"\n🔍 搜索: '{keyword}'")

    index_file = STORAGE_DIR / "chunk_metadata.json"
    with open(index_file, 'r', encoding='utf-8') as f:
        index_data = json.load(f)

    results = []
    keyword_lower = keyword.lower()

    for doc_id, doc_info in index_data['chunks'].items():
        storage_file = doc_info['storage_file']
        chunks_file = STORAGE_DIR / storage_file

        with open(chunks_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        for chunk in data['chunks']:
            if keyword_lower in chunk['content'].lower():
                results.append({
                    'document': data['document_name'],
                    'chunk_index': chunk['chunk_index'],
                    'snippet': chunk['content'][:100]
                })

    print(f"\n找到 {len(results)} 个结果：\n")
    for idx, result in enumerate(results, 1):
        print(f"{idx}. {result['document']} - 分块 #{result['chunk_index']}")
        print(f"   {result['snippet']}...\n")


# ============ 合并和分割 ============
def merge_chunks(document_ids):
    """合并多个文档的分块"""
    print(f"\n🔗 合并分块")

    index_file = STORAGE_DIR / "chunk_metadata.json"
    with open(index_file, 'r', encoding='utf-8') as f:
        index_data = json.load(f)

    merged_chunks = []
    doc_names = []

    for doc_id in document_ids:
        if doc_id not in index_data['chunks']:
            print(f"⚠️  未找到文档: {doc_id}")
            continue

        storage_file = index_data['chunks'][doc_id]['storage_file']
        chunks_file = STORAGE_DIR / storage_file

        with open(chunks_file, 'r', encoding='utf-8') as f:
            data = json.load(f)

        merged_chunks.extend(data['chunks'])
        doc_names.append(data['document_name'])

    # 保存合并结果
    output_file = Path(f"merged_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump({
            'merged_documents': doc_names,
            'total_chunks': len(merged_chunks),
            'created_at': datetime.now().isoformat(),
            'chunks': merged_chunks
        }, f, ensure_ascii=False, indent=2)

    print(f"✅ 已合并 {len(document_ids)} 个文档的 {len(merged_chunks)} 个分块")
    print(f"📁 保存到: {output_file}")


# ============ 统计词频 ============
def analyze_vocabulary(document_id, top_n=20):
    """分析文档的词频"""
    import re
    from collections import Counter

    print(f"\n📚 词频分析")

    index_file = STORAGE_DIR / "chunk_metadata.json"
    with open(index_file, 'r', encoding='utf-8') as f:
        index_data = json.load(f)

    if document_id not in index_data['chunks']:
        print(f"❌ 文档不存在: {document_id}")
        return

    storage_file = index_data['chunks'][document_id]['storage_file']
    chunks_file = STORAGE_DIR / storage_file

    with open(chunks_file, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 合并所有文本
    all_text = ' '.join([chunk['content'] for chunk in data['chunks']])

    # 提取单词（简单分词）
    words = re.findall(r'\w+', all_text.lower())

    # 过滤停用词
    stopwords = {
        'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
        'of', 'with', 'is', 'are', 'was', 'were', 'be', 'been', 'being'
    }
    words = [w for w in words if w not in stopwords and len(w) > 2]

    # 计算词频
    word_freq = Counter(words)

    print(f"\n前 {top_n} 高频词：")
    print("-" * 40)
    for word, freq in word_freq.most_common(top_n):
        bar = "█" * (freq // 10) if freq >= 10 else "▓"
        print(f"{word:20} {freq:4} {bar}")


# ============ 命令行接口 ============
def main():
    parser = argparse.ArgumentParser(description="RAG 分块系统 - 辅助工具")
    subparsers = parser.add_subparsers(dest='command', help='命令')

    # analyze 命令
    subparsers.add_parser('analyze', help='分析存储使用情况')

    # export 命令
    export_parser = subparsers.add_parser('export', help='导出分块')
    export_parser.add_argument('document_id', help='文档 ID')
    export_parser.add_argument('--format', choices=['json', 'csv', 'txt'],
                               default='json', help='导出格式')

    # cleanup 命令
    cleanup_parser = subparsers.add_parser('cleanup', help='清理旧分块')
    cleanup_parser.add_argument('--days', type=int, default=30,
                                help='保留天数')

    # search 命令
    search_parser = subparsers.add_parser('search', help='搜索文本')
    search_parser.add_argument('keyword', help='搜索关键词')

    # merge 命令
    merge_parser = subparsers.add_parser('merge', help='合并分块')
    merge_parser.add_argument('document_ids', nargs='+', help='文档 IDs')

    # vocab 命令
    vocab_parser = subparsers.add_parser('vocab', help='词频分析')
    vocab_parser.add_argument('document_id', help='文档 ID')
    vocab_parser.add_argument('--top', type=int, default=20,
                              help='显示前 N 个词')

    args = parser.parse_args()

    if args.command == 'analyze':
        analyze_storage()
    elif args.command == 'export':
        export_chunks(args.document_id, args.format)
    elif args.command == 'cleanup':
        cleanup_old_chunks(args.days)
    elif args.command == 'search':
        search_text(args.keyword)
    elif args.command == 'merge':
        merge_chunks(args.document_ids)
    elif args.command == 'vocab':
        analyze_vocabulary(args.document_id, args.top)
    else:
        parser.print_help()


if __name__ == '__main__':
    main()